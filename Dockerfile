FROM python:3.12-slim
WORKDIR /srv/app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MACHINA_DIR=/data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -M -u 10001 operator && mkdir /data && chown operator /data
COPY app.py engine.py ./
COPY web ./web
COPY examples ./examples
USER operator
EXPOSE 8000
CMD ["python","-m","uvicorn","app:app","--host","0.0.0.0","--port","8000","--workers","1"]
