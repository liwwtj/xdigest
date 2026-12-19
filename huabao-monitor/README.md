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
4. 先用下面的试读模式检查多轮快照。验证通过再启用守护模式。两种模式和 watch 三选一，切换前 Ctrl+C 停止。

## 持续试读与本地守护

沿用前文设置的 PID、表格 ID。试读无须密钥，不向 Bark 发送数据。另开 PowerShell 用 Get-Content .\\dry.log -Wait 查看时间、行数和新增提示。

```powershell
py monitor.py dry-run --pid $clientPid --grid $gridId --interval 30 2>> dry.log
```

完成 test-bark 和客户端验证后，可在设置了密钥的终端运行以下命令。

```powershell
py monitor.py guard --pid $clientPid --grid $gridId --interval 30 2>> monitor.log
```

守护父进程每 300 秒检查 Python 子进程。首次异常退出将在检查时重启一次，重新建立基线，期间可能漏报。再次退出时告警。首次检查仍未读取成功，或距上次成功读取达到 300 秒与两倍轮询间隔中的较大值，发送异常提醒。相同故障连续出现只在发送成功前重试。读取卡住仅告警，避免重复启动。不会重启证券客户端。

守护父进程本身退出后没有外部恢复机制。保留当前 Windows 登录会话和终端，跨日后重新启动。该模式无需 WorkBuddy，尚未在 Windows 部署验证。
