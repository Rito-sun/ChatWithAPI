import uvicorn

from backend.app.config import settings
from backend.app.main import app


def main():
    uvicorn.run(app, host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    main()
