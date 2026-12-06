FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
COPY dashboard dashboard
COPY data data
COPY serve.py .
ENV HOST=0.0.0.0 PORT=8000
EXPOSE 8000
USER 65534
CMD ["python", "serve.py"]
