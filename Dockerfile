FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-deu tesseract-ocr-eng imagemagick && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app.py index.html login.html ./
RUN useradd -u 10001 -m drivecost && mkdir /data && chown drivecost /data
USER drivecost
ENV DATA_DIR=/data
EXPOSE 8080
CMD ["python","app.py"]
