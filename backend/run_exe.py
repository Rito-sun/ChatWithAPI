import uvicorn

from backend.app.config import settings


def main():
    uvicorn.run("backend.app.main:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    main()
