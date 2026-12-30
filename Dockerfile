FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
COPY dashboard dashboard
COPY data data
COPY ML/data/sdm_indices_2027.csv ML/data/status_2027_v25.csv ML/data/forecast_2027_v32.csv ML/data/validation_2026_v32.csv ML/data/
COPY ML/decay_score.py ML/decay_score.py
COPY serve.py .
COPY scripts/developer_account.py scripts/developer_account.py
ENV HOST=0.0.0.0 PORT=10000
EXPOSE 10000
ENV SDM_PROFILE_DIR=/var/lib/skill-decay
RUN mkdir -p /var/lib/skill-decay && chown 65534:65534 /var/lib/skill-decay
VOLUME ["/var/lib/skill-decay"]
USER 65534
CMD ["python", "serve.py"]
