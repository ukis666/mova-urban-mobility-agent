"""`python -m mova.web` starts the dashboard on http://127.0.0.1:8765 (configurable)."""

import uvicorn

from mova.config import get_settings


def main() -> None:
    s = get_settings()
    print(f"MOVA dashboard: http://{s.web_host}:{s.web_port}  (model {s.model}, think mode {s.think_mode})")
    uvicorn.run("mova.web.app:app", host=s.web_host, port=s.web_port, log_level="info")


if __name__ == "__main__":
    main()
