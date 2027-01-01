FROM scratch AS files
COPY src src
COPY dashboard dashboard
COPY data data
COPY ML/data/forecast_2027_v32_plus.csv ML/data/validation_2026_v32_plus.csv ML/data/
COPY serve.py .
COPY scripts/developer_account.py scripts/developer_account.py

FROM python:3.14-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=pip_ca,target=/etc/ssl/certs/ca-certificates.crt pip install --no-cache-dir -r requirements.txt
COPY --from=files / /app/
ENV HOST=0.0.0.0 PORT=10000
EXPOSE 10000
ENV SDM_PROFILE_DIR=/var/lib/skill-decay
RUN chmod -R a+rX /app && mkdir -p /var/lib/skill-decay && chown 65534:65534 /var/lib/skill-decay
VOLUME ["/var/lib/skill-decay"]
USER 65534
CMD ["python", "serve.py"]
