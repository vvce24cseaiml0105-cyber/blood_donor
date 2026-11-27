#!/bin/bash
# ---------------------------------------------------------------------------
# EC2 Launch Template "User data" for Amazon Linux 2023.
# Every instance started by the Auto Scaling Group runs this on first boot,
# so new instances come up identical and ready to serve traffic.
# Replace REPO_URL with your GitHub repository. Secrets are pulled from
# AWS Systems Manager Parameter Store - never hardcode them here.
# ---------------------------------------------------------------------------
set -euo pipefail
REPO_URL="https://github.com/<your-username>/Online-Blood-Donor-Finder.git"
APP_DIR=/opt/blood-donor-finder
REGION=$(curl -s -H "X-aws-ec2-metadata-token: $(curl -s -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')" http://169.254.169.254/latest/meta-data/placement/region)

dnf update -y
dnf install -y git python3.11 python3.11-pip nginx

git clone "$REPO_URL" "$APP_DIR"
python3.11 -m venv "$APP_DIR/venv"
"$APP_DIR/venv/bin/pip" install -r "$APP_DIR/deployment/requirements_deployment.txt"

param() { aws ssm get-parameter --region "$REGION" --with-decryption --name "/blood-donor-finder/$1" --query Parameter.Value --output text; }
cat > "$APP_DIR/.env" <<ENV
APP_ENV=production
SECRET_KEY=$(param SECRET_KEY)
DB_HOST=$(param DB_HOST)
DB_PORT=3306
DB_USER=$(param DB_USER)
DB_PASSWORD=$(param DB_PASSWORD)
DB_NAME=blood_donor_finder
BEHIND_PROXY=true
SESSION_COOKIE_SECURE=false
ENV
chmod 600 "$APP_DIR/.env"
chown -R ec2-user:ec2-user "$APP_DIR"

cp "$APP_DIR/deployment/nginx.conf" /etc/nginx/conf.d/blood-donor-finder.conf
cp "$APP_DIR/deployment/gunicorn.service" /etc/systemd/system/blood-donor-finder.service
systemctl daemon-reload
systemctl enable --now blood-donor-finder nginx
