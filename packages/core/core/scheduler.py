"""轻量定时任务调度注册表（早晚简报 / RSS 抓取 / 表格巡检 / 心跳巡检）。

真实部署时由平台侧定时器（cron / serverless 定时触发器）按固定节奏调用
Scheduler.run(job_id)；本地仿真由 Web 控制台按钮或 start.py 循环触发。
"""
from .utils import now_iso


class Scheduler:
    def __init__(self, db):
        self.db = db
        self.jobs: dict[str, dict] = {}

    def register(self, job_id: str, desc: str, fn) -> None:
        """fn(now) -> list[Outbound]"""
        self.jobs[job_id] = {"id": job_id, "desc": desc, "fn": fn}

    def run(self, job_id: str, now=None) -> list:
        job = self.jobs.get(job_id)
        if not job:
            raise KeyError(f"未注册的定时任务: {job_id}")
        self.db.audit("scheduler", job_id, "scheduled_run", "")
        replies = job["fn"](now) or []
        self.db.audit(
            job_id,
            job_id,
            "scheduled_out",
            f"{len(replies)} 条输出 @ {now_iso()}",
        )
        return replies

    def list(self) -> list[dict]:
        return [{"id": j["id"], "desc": j["desc"]} for j in self.jobs.values()]
