"""Passive single-account, single-session order monitor."""
import argparse
import json
import logging
import multiprocessing as mp
import os
import time
from datetime import datetime, timedelta, timezone
from urllib import request, parse

CN = timezone(timedelta(hours=8))
FIELDS = "委托编号 证券代码 证券名称 买卖方向 委托价格 委托数量 委托时间".split()
ALIASES = {"合同编号": "委托编号", "委托号": "委托编号", "买卖标志": "买卖方向",
           "操作": "买卖方向", "股票代码": "证券代码", "股票名称": "证券名称"}
SAMPLE = dict(zip(FIELDS, ["T01", "000000", "模拟股票", "买入", "12.34", "100", "10:23:15"]))


def decode(headers, cells):
    keys = [ALIASES.get(h, h) for h in headers]
    if any(keys.count(k) != 1 for k in FIELDS):
        raise ValueError("请核对表头映射")
    orders = []
    for values in cells:
        row = dict(zip(keys, values, strict=True))
        if not row["买卖方向"]:
            raise ValueError("方向为空")
        if row["买卖方向"] not in ("买入", "卖出", "证券买入", "证券卖出"):
            logging.warning("跳过非支持方向")
            continue
        if not all(row[k] for k in FIELDS):
            raise ValueError("不完整委托")
        orders.append(row)
    return orders


def snapshot(pid, grid_id, inspect=False):
    from pywinauto import Desktop
    grids = []
    for win in Desktop(backend="uia").windows(process=pid, visible_only=True):
        for kind in ("DataGrid", "Table", "List"):
            for grid in win.descendants(control_type=kind):
                if not grid.is_visible():
                    continue
                aid = grid.element_info.automation_id
                headers = [h.window_text().strip() for h in grid.descendants(control_type="HeaderItem")]
                if inspect:
                    print(kind, repr(aid), headers)
                elif aid == grid_id and aid:
                    grids.append((grid, headers))
    if inspect:
        return
    if len(grids) != 1:
        raise RuntimeError("未唯一定位表格")
    grid, headers = grids[0]
    pattern = grid.iface_grid
    n = pattern.CurrentRowCount
    if pattern.CurrentColumnCount != len(headers):
        raise ValueError("列数不符")
    cells = [[pattern.GetItem(i, j).CurrentName.strip() for j in range(len(headers))]
             for i in range(n)]
    if pattern.CurrentRowCount != n:
        raise RuntimeError("读取时行数改变")
    return decode(headers, cells)


def message(row, test=False):
    side = row["买卖方向"][-2:]
    title = ("【测试通知】" if test else "") + f"【新增{side}委托】"
    body = ("股票：{证券名称}（{证券代码}）\n价格：{委托价格}元\n数量：{委托数量}股"
            "\n委托时间：{委托时间}\n编号：{委托编号}").format_map(row)
    return title, body


def bark(title, body):
    server = os.getenv("BARK_SERVER", "https://api.day.app").rstrip("/")
    if parse.urlsplit(server).scheme != "https":
        raise ValueError("需要 HTTPS")
    data = json.dumps(dict(device_key=os.environ["BARK_DEVICE_KEY"], title=title, body=body))
    req = request.Request(server + "/push", data.encode(), {"Content-Type": "application/json"})
    with request.urlopen(req, timeout=6) as response:
        if json.load(response).get("code") != 200:
            raise RuntimeError("Bark 拒绝请求")


def deliver(send, *args):
    for attempt in range(3):
        try:
            send(*args)
            if send is bark:
                logging.info("通知已受理")
            return True
        except Exception as exc:
            logging.warning("推送失败 %s", type(exc).__name__)
            if attempt < 2:
                time.sleep(2 ** attempt)
    return False


class Monitor:
    def __init__(self):
        self.seen = None
        self.pending = {}

    def tick(self, rows, send):
        if self.seen is None:
            self.seen = {r["委托编号"] for r in rows}
            logging.info("基线 %d", len(self.seen))
            return
        for row in rows:
            key = row["委托编号"]
            if key not in self.seen:
                self.pending[key] = row
        for key, row in list(self.pending.items()):
            if deliver(send, *message(row)):
                self.seen.add(key)
                del self.pending[key]


def run(read, send, interval, cycles=None, heartbeat=None):
    monitor = Monitor()
    day = datetime.now(CN).date()
    count = 0
    while cycles is None or count < cycles:
        if datetime.now(CN).date() != day:
            raise SystemExit("跨日停止，请确认当日委托页后重新启动")
        try:
            rows = read()
            if heartbeat is not None:
                heartbeat.value = time.monotonic()
            logging.info("快照 %d", len(rows))
            monitor.tick(rows, send)
        except Exception as exc:
            logging.error("读取失败 %s，请检查页面和控件", type(exc).__name__)
        count += 1
        if cycles is None or count < cycles:
            time.sleep(interval)


def dry_send(title, body):
    logging.info("试读检测到新增委托，未联网")


def worker(pid, grid, interval, heartbeat):
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    run(lambda: snapshot(pid, grid), bark, interval, heartbeat=heartbeat)


def health(alive, last, now, interval):
    if not alive:
        return "进程已退出"
    if not last or now - last >= max(300, interval * 2):
        return "长时间未成功读取委托表"
    return "正常"


def guard(pid, grid, interval):
    day = datetime.now(CN).date()
    heartbeat = mp.Value("d", 0, lock=False)
    child = None
    restarted = False
    alerted = None
    try:
        while datetime.now(CN).date() == day:
            if child is None:
                heartbeat.value = 0
                child = mp.Process(target=worker, args=(pid, grid, interval, heartbeat))
                child.start()
                logging.info("监控子进程启动 PID=%d", child.pid)
            time.sleep(300)
            if datetime.now(CN).date() != day:
                break
            status = health(child.is_alive(), heartbeat.value, time.monotonic(), interval)
            logging.info("守护检查 %s", status)
            if not child.is_alive() and not restarted:
                child.join()
                child = None
                restarted = True
                logging.warning("将重启一次并重新建立基线，停机期间可能漏报")
                continue
            if status == "正常":
                alerted = None
            elif status != alerted:
                if deliver(bark, "【委托监控异常】", status + "，请检查服务器和当日委托页面"):
                    alerted = status
    finally:
        if child is not None and child.is_alive():
            child.terminate()
            child.join(timeout=5)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["inspect", "check", "demo", "test-bark", "watch", "dry-run", "guard"])
    p.add_argument("--pid", type=int)
    p.add_argument("--grid")
    p.add_argument("--interval", type=int, default=30)
    a = p.parse_args()
    if a.interval < 1:
        p.error("间隔须为正整数")
    if a.mode in ("watch", "test-bark", "guard") and not os.getenv("BARK_DEVICE_KEY"):
        p.error("请在本机设置 BARK_DEVICE_KEY")
    if a.mode == "demo":
        data = iter([[], [SAMPLE], [SAMPLE], [SAMPLE, dict(SAMPLE, 委托编号="T02", 买卖方向="卖出")]])
        run(lambda: next(data), print, a.interval, 4)
    elif a.mode == "test-bark":
        raise SystemExit(0 if deliver(bark, *message(SAMPLE, True)) else 1)
    elif not a.pid:
        p.error("需要 --pid")
    elif a.mode == "inspect":
        snapshot(a.pid, None, True)
    elif not a.grid:
        p.error("需要 --grid")
    elif a.mode == "check":
        print("可解析行数", len(snapshot(a.pid, a.grid)))
    elif a.mode == "guard":
        guard(a.pid, a.grid, a.interval)
    else:
        send = dry_send if a.mode == "dry-run" else bark
        run(lambda: snapshot(a.pid, a.grid), send, a.interval)
