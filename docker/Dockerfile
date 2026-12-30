# Netease_url 纯网易云音乐单音源镜像
# 依赖均为纯 Python / manylinux / musllinux 可用的包，Alpine 基础镜像可直接构建
# 已包含 SQLite 标准库与 MySQL 缓存依赖 pymysql
FROM python:3.12-alpine3.23
WORKDIR /app
RUN apk add --no-cache ffmpeg
# VERSION 随 COPY . . 进入 /app/VERSION，后端接口与页面页脚统一读取该文件
COPY requirements.txt requirements.txt
RUN pip3 config set global.index-url https://mirrors.aliyun.com/pypi/simple/ && \
    pip3 install --no-cache-dir -r requirements.txt
COPY . .
RUN chmod +x /app/scripts/entrypoint.sh /app/scripts/start.sh
ENV TZ=Asia/Shanghai
ENV WEB_ACCESS_ENABLED=1
EXPOSE 5000
CMD ["/app/scripts/entrypoint.sh"]
