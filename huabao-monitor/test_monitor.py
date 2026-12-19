import json
import unittest
from unittest.mock import Mock, patch
import monitor as m


class Tests(unittest.TestCase):
    def test_baseline(self):
        send = Mock()
        monitor = m.Monitor()
        monitor.tick([m.SAMPLE], send)
        sell = dict(m.SAMPLE, 委托编号="T02", 买卖方向="卖出")
        monitor.tick([m.SAMPLE, sell, sell], send)
        monitor.tick([sell], send)
        send.assert_called_once_with(*m.message(sell))

    @patch("monitor.time.sleep")
    def test_pending(self, sleep):
        send = Mock(side_effect=[TimeoutError] * 3 + [None])
        monitor = m.Monitor()
        monitor.tick([], send)
        monitor.tick([m.SAMPLE], send)
        self.assertTrue(monitor.pending)
        monitor.tick([], send)
        monitor.tick([m.SAMPLE], send)
        self.assertEqual(send.call_count, 4)
        self.assertFalse(monitor.pending)

    def test_schema(self):
        self.assertEqual(m.decode(m.FIELDS, [list(m.SAMPLE.values())]), [m.SAMPLE])
        with self.assertRaises(ValueError):
            m.decode([], [])
        with self.assertRaises(ValueError):
            m.decode(m.FIELDS, [["x"]])

    @patch.dict("os.environ", BARK_DEVICE_KEY="dummy", BARK_SERVER="https://example.invalid")
    @patch("monitor.request.urlopen")
    def test_bark(self, post):
        response = post.return_value.__enter__.return_value
        response.read.return_value = b'{"code":200}'
        m.bark(*m.message(m.SAMPLE, True))
        req = post.call_args.args[0]
        self.assertEqual(req.full_url, "https://example.invalid/push")
        self.assertIn("测试通知", json.loads(req.data)["title"])
        response.read.return_value = b'{"code":400}'
        with self.assertRaises(RuntimeError):
            m.bark("test", "test")

    @patch("monitor.time.sleep")
    def test_recovery(self, sleep):
        read = Mock(side_effect=[RuntimeError, [m.SAMPLE], RuntimeError, [m.SAMPLE]])
        send = Mock()
        m.run(read, send, 30, 4)
        send.assert_not_called()
        self.assertEqual(read.call_count, 4)

    def test_health(self):
        self.assertEqual(m.health(True, 99, 100, 30), "正常")
        self.assertIn("退出", m.health(False, 99, 100, 30))
        self.assertIn("未成功", m.health(True, 1, 302, 30))

    @patch("monitor.request.urlopen")
    @patch("monitor.time.sleep")
    def test_dry_run(self, sleep, post):
        heartbeat = Mock(value=0)
        read = Mock(side_effect=[[], [m.SAMPLE], RuntimeError])
        with self.assertLogs(level="INFO") as logs:
            m.run(read, m.dry_send, 30, 3, heartbeat)
        self.assertTrue(any("试读检测" in x for x in logs.output))
        self.assertGreater(heartbeat.value, 0)
        post.assert_not_called()

    @patch("monitor.bark")
    @patch("monitor.mp.Process")
    @patch("monitor.time.sleep", side_effect=[None, None, None, KeyboardInterrupt])
    def test_guard_restart_once(self, sleep, process, notify):
        process.return_value.is_alive.return_value = False
        process.return_value.pid = 123
        with self.assertRaises(KeyboardInterrupt):
            m.guard(123, "grid", 30)
        self.assertEqual(process.call_count, 2)
        notify.assert_called_once()
        sleep.assert_called_with(300)
