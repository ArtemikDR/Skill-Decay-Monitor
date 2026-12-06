import os

from waitress import serve

from dashboard.app import app


if __name__ == "__main__":
    serve(app, host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "8000")))
