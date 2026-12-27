FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
COPY dashboard dashboard
COPY data data
COPY ML/data/sdm_indices_2027.csv ML/data/sdm_indices_2027.csv
COPY ML/data/vekha_ide_observed_2026.csv ML/data/vekha_ide_observed_2026.csv
COPY ML/data/vekha_cloud_observed_2026.csv ML/data/vekha_cloud_observed_2026.csv
COPY serve.py .
COPY scripts/developer_account.py scripts/developer_account.py
COPY scripts/weekly_report.py scripts/weekly_report.py
ENV HOST=0.0.0.0 PORT=10000
EXPOSE 10000
ENV SDM_PROFILE_DIR=/var/lib/skill-decay
RUN mkdir -p /var/lib/skill-decay && chown 65534:65534 /var/lib/skill-decay
VOLUME ["/var/lib/skill-decay"]
USER 65534
CMD ["python", "serve.py"]
