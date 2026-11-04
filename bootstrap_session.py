"""把当前可用的学习通登录态导入 App 的数据目录，免去在界面里重新登录。

用法：python D:\\dsh-work\\app\\bootstrap_session.py
"""
import sys, os
from datetime import datetime

sys.path.insert(0, r"D:\dsh-work\app")
sys.path.insert(0, r"D:\Downloads\Xuexitong-mcp")

from schedule_data import ScheduleModel, Session, app_data_dir
from xuexitong_mcp.client import ChaoxingClient

print("数据目录:", app_data_dir())

c = ChaoxingClient()
lg = c.ensure_login()
print("登录:", lg.ok, "|", lg.msg)
if not lg.ok:
    sys.exit(2)

# 保存 cookie 会话
cookies = {k.name: k.value for k in c.session.cookies}
Session(cookies=cookies, saved_at=datetime.now().isoformat(timespec="seconds")).save()
print("已保存会话, cookie 数量:", len(cookies))

# 保存课表缓存
raw = c.fetch_schedule_full()
m = ScheduleModel.from_raw(raw)
m.save_cache()
print("已保存课表缓存:", len(m.lessons), "条")

# 回读校验
s = Session.load()
print("回读会话:", "有" if s else "无", "| cookie:", len(s.cookies) if s else 0)
m2 = ScheduleModel.load_cache()
print("回读缓存:", len(m2.lessons) if m2 else 0, "条")
