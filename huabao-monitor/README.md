# 华宝智投委托提醒 MVP

仅供单账户、单交易日实测。Linux 上已通过模拟测试，尚未连接 Windows 华宝客户端或真实 Bark。只读取 UI Automation，不发送按键、点击、刷新请求或交易指令。使用前核实券商协议和允许频率。

## Windows PowerShell

在本目录用 Python 3.10+ 运行。demo 只输出模拟消息，四轮后退出。

```powershell
py -m unittest -v
py monitor.py demo --interval 1
py -m pip install pywinauto
$clientPid = [int](Read-Host '任务管理器中交易窗口的 PID')
py monitor.py inspect --pid $clientPid
$gridId = Read-Host '当日委托表格的 AutomationId'
py monitor.py check --pid $clientPid --grid $gridId
```

先手动打开“当日委托”，等待加载完成，取消筛选并保持同一账户。inspect 仅列候选表格类型、ID 和表头。核对表头和 check 行数，手动刷新前后重复检查。必须确认表格唯一、列顺序一致、完整行可读、编号日内唯一、空表确实无委托。只验证空表不能证明有数据时可读。

读取器假设表格有非空 AutomationId、HeaderItem、GridPattern 且单元格 Name 为值。若检查失败，先核实控件和字段映射，再评估 Win32 或 OCR。尚未实现事件订阅和 OCR。方向仅支持买入、卖出及带证券前缀的形式。不要用成交页或可撤单页替代。

## 推送和监控

只在可信本机设置密钥。默认 Bark 服务会收到委托明文内容，按需改成可信自建 HTTPS 服务。测试命令会向手机发送带测试标记的虚构数据。

```powershell
$env:BARK_SERVER = 'https://api.day.app'
$env:BARK_DEVICE_KEY = [Net.NetworkCredential]::new('', (Read-Host 'Bark Key' -AsSecureString)).Password
py monitor.py test-bark
py monitor.py watch --pid $clientPid --grid $gridId --interval 30 2>> monitor.log
```

Ctrl+C 停止。每轮完成后等待 30 秒，可调整。每次启动首个成功快照静默建基线，进程退出会丢失待发送记录，停机期间的委托可能漏报。每条失败最多连续尝试三次，之后留待下一次成功读取时重试。网络超时可能重复提醒。按北京时间跨日停止，次日开盘前重新确认页面并启动。

## 实机验收

1. 确认手机收到测试消息。观察多轮日志，核实客户端能自动更新。读取成功不能证明数据新鲜。
2. 经本人配合断开远程桌面，重连后检查日志时间及表格变化。不要注销。
3. 由本人在其他终端手动提交计划内委托，记录提交、表格首次出现、日志及手机到达时间，核对字段与重复提醒。如果只有手动刷新才出现，当前方案无法实时监控。
4. 验证稳定后再配置本地每五分钟检查进程及最近成功快照。退出后仅在同一有效会话内尝试恢复，恢复失败再告警。初版未部署守护任务。
