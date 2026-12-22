
import json
from pathlib import Path

from stitch.api.v2.app import create_v2_app


def main() -> None:
    app = create_v2_app()
    app.servers = [{"url": "/api/v2"}]
    output = Path(__file__).resolve().parents[1] / "v2" / "openapi.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(
        json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(output)


if __name__ == "__main__":
    main()
