FROM python:3.12-slim

WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.143.0 uvicorn==0.54.0 pydantic==2.14.1
COPY server.py /app/server.py
ENV ACCOUNT_DB_PATH=/data/accounts.db
VOLUME /data
EXPOSE 8100
CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "8100"]
