# 商用现场 HTTPS / TLS 反向代理部署说明

企业微信应用通知、员工手机端（`/m`）以及跨小区集团运维汇总在公网场景下均要求强制 HTTPS 加密传输。

## 方案 A：Caddy 自动证书（推荐，零运维）

1. 将域名（如 `lift.example.com`）解析到服务器公网 IP，并放行防火墙 `80 / 443` 端口。
2. 修改 `deploy/tls/Caddyfile` 中的域名。
3. 启动服务：
   ```bash
   caddy run --config deploy/tls/Caddyfile
   ```

## 方案 B：Nginx 手动证书 / 内网自签证书

1. 将证书放入 `/etc/nginx/ssl/`（或对应 Windows Nginx 目录）。
2. 修改 `deploy/tls/nginx-https.conf` 中的 `server_name` 与证书路径。
3. 加载配置并确认 `/ws/` WebSocket 升级头与 `client_max_body_size 150M`（用于前端热更新 ZIP 与 `.onnx` 模型上传）已生效。
