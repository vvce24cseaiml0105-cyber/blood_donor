# AWS Deployment Guide – Online Blood Donor Finder

> **Status:** This project is *deployment-ready*. It has **not** been deployed to AWS
> as part of the code delivery. Follow this guide with your own AWS account to deploy it.
> Costs: everything below fits the AWS Free Tier except the Application Load Balancer and
> NAT gateways (avoid NAT by following step 2). **Delete the resources after your evaluation.**

---

## 1. Target architecture

```
                     Internet
                        │  HTTP :80 (HTTPS :443 with ACM certificate)
                ┌───────▼────────┐
                │ Application    │  sg-alb : allow 80/443 from 0.0.0.0/0
                │ Load Balancer  │  health check → GET /health
                └───┬────────┬───┘
         ┌──────────▼─┐    ┌─▼──────────┐   Auto Scaling Group (min 1, desired 2, max 4)
         │ EC2  AZ-a  │    │ EC2  AZ-b  │   sg-app : allow 80 ONLY from sg-alb
         │ Nginx →    │    │ Nginx →    │            allow 22 only from your IP (optional)
         │ Gunicorn → │    │ Gunicorn → │   Stateless Flask app (signed-cookie sessions)
         │ Flask      │    │ Flask      │
         └──────┬─────┘    └─────┬──────┘
                └───────┬────────┘   MySQL :3306
                 ┌──────▼───────┐    sg-db : allow 3306 ONLY from sg-app
                 │ Amazon RDS   │    private subnets, not publicly accessible
                 │ MySQL 8.0    │    automated backups, optional Multi-AZ
                 └──────────────┘
```

Why this scales:
* **Stateless app tier** – sessions are signed cookies and every request re-reads the user from MySQL, so any EC2 instance can serve any request. No sticky sessions needed.
* **Auto Scaling** adds/removes identical instances (launched from one Launch Template + `ec2_user_data.sh`) based on CPU or request count.
* **ALB** spreads traffic across Availability Zones and stops routing to instances whose `/health` check fails (it returns `503` if the database is unreachable).
* **RDS** provides managed MySQL with backups, patching and optional Multi-AZ failover; read replicas can be added for read-heavy search traffic.
* **Indexes** (`idx_donors_search (blood_group, city, availability)`) keep searches fast as data grows.

---

## 2. Network (VPC)

Use the **default VPC** for a college demo (simplest), or create one with:
* 2 public subnets (ALB + EC2) in two AZs
* 2 private subnets (RDS) in the same two AZs

EC2 instances in public subnets with public IPs can reach GitHub/PyPI without a NAT gateway.

## 3. Security groups (controlled network access)

| Name     | Inbound rule                          | Source              |
|----------|---------------------------------------|---------------------|
| `sg-alb` | HTTP 80, HTTPS 443                    | `0.0.0.0/0`         |
| `sg-app` | HTTP 80                               | `sg-alb` (SG id)    |
| `sg-app` | SSH 22 (optional, for debugging)      | *My IP* only        |
| `sg-db`  | MySQL/Aurora 3306                     | `sg-app` (SG id)    |

The database is never reachable from the internet; only app instances can talk to it.

## 4. Amazon RDS for MySQL

1. RDS → **Create database** → *Standard create* → **MySQL 8.0**.
2. Template: **Free tier** (`db.t3.micro` / `db.t4g.micro`, 20 GB gp3).
3. DB instance identifier: `blood-donor-finder-db`; master username e.g. `bdf_admin`; set a strong password.
4. Connectivity: your VPC, **Public access: No**, security group **`sg-db`**.
5. Additional configuration: initial database name `blood_donor_finder`; enable automated backups.
6. Create, then copy the **Endpoint** (e.g. `blood-donor-finder-db.xxxx.ap-south-1.rds.amazonaws.com`).

*(Optional TLS)* download the RDS CA bundle to the instance and set `DB_SSL_CA=/opt/blood-donor-finder/global-bundle.pem`.

## 5. Store secrets in Systems Manager Parameter Store

Systems Manager → Parameter Store → create **SecureString** parameters:

| Name                               | Value                                   |
|------------------------------------|-----------------------------------------|
| `/blood-donor-finder/SECRET_KEY`   | output of `python -c "import secrets;print(secrets.token_hex(32))"` |
| `/blood-donor-finder/DB_HOST`      | RDS endpoint                            |
| `/blood-donor-finder/DB_USER`      | RDS master (or app) user                |
| `/blood-donor-finder/DB_PASSWORD`  | RDS password                            |

Create an **IAM role** for EC2 (`bdf-ec2-role`) with `AmazonSSMReadOnlyAccess` (or a narrower policy for `/blood-donor-finder/*`) and `AmazonSSMManagedInstanceCore` (lets you use Session Manager instead of SSH).

## 6. Push the code to GitHub

```bash
git init
git add .
git commit -m "Online Blood Donor Finder"
git branch -M main
git remote add origin https://github.com/<your-username>/Online-Blood-Donor-Finder.git
git push -u origin main
```

`.env` is in `.gitignore` – confirm it is **not** pushed.

## 7. Single EC2 instance (do this first)

1. EC2 → **Launch instance** → Amazon Linux 2023, `t2.micro`/`t3.micro`.
2. Security group `sg-app` (temporarily also allow HTTP 80 from your IP to test directly).
3. IAM instance profile: `bdf-ec2-role`.
4. **User data**: paste `deployment/ec2_user_data.sh` (edit `REPO_URL` first).
5. After ~3 minutes, connect (Session Manager or SSH) and initialise the database **once**:

```bash
cd /opt/blood-donor-finder
source venv/bin/activate
# add ADMIN_EMAIL / ADMIN_PASSWORD temporarily to .env, then:
flask --app app init-db          # add --seed only if you want the labelled TEST donors
sudo systemctl restart blood-donor-finder
curl http://localhost/health      # → {"database":"ok","status":"ok"}
```

Remove `ADMIN_PASSWORD` from `.env` afterwards.

## 8. Application Load Balancer

1. EC2 → **Target groups** → Create: type *Instances*, protocol HTTP 80, health check path **`/health`**, healthy threshold 2, interval 15 s.
2. Register the instance from step 7.
3. EC2 → **Load balancers** → *Application Load Balancer*, internet-facing, the two public subnets, security group `sg-alb`, listener HTTP 80 → the target group.
4. Open the ALB DNS name in a browser.
5. (Recommended) Request a certificate in **ACM**, add an HTTPS 443 listener, redirect 80 → 443, then set `SESSION_COOKIE_SECURE=true` in Parameter Store/user data.

`BEHIND_PROXY=true` makes Flask trust the ALB's `X-Forwarded-*` headers (Werkzeug `ProxyFix`).

## 9. Auto Scaling Group

1. EC2 → **Launch templates** → Create from the working instance settings: AMI Amazon Linux 2023, `t3.micro`, `sg-app`, IAM profile `bdf-ec2-role`, user data = `ec2_user_data.sh`.
2. EC2 → **Auto Scaling groups** → Create: the launch template, both public subnets, attach to the existing target group, **ELB health checks on**, grace period 300 s.
3. Capacity: min **1**, desired **2**, max **4**.
4. Scaling policy: *Target tracking* → Average CPU utilisation **50 %** (or ALB request count per target, e.g. 200).
5. Terminate the original stand-alone instance once the ASG instances are healthy.

### Demonstrating scaling during evaluation
* Show the Target group's two healthy targets in different AZs.
* Generate load (e.g. `ab -n 20000 -c 100 http://<alb-dns>/search?blood_group=O%2B`) and show the ASG activity history launching an extra instance.
* Stop one instance – the ALB keeps serving from the other and the ASG replaces it.

## 10. Monitoring & operations

* **CloudWatch**: ALB 5xx/latency, ASG CPU, RDS CPU/connections/free storage. Add an alarm for `UnHealthyHostCount > 0`.
* Logs: `journalctl -u blood-donor-finder -f` on an instance (or install the CloudWatch agent).
* Deploy a new version: push to GitHub, then *Instance refresh* on the ASG (new instances clone the latest code).

## 11. Security checklist

- [ ] `SECRET_KEY` is long, random and stored in Parameter Store
- [ ] RDS is **not** publicly accessible; `sg-db` only allows `sg-app`
- [ ] `sg-app` only allows traffic from `sg-alb` (+ SSH from your IP, or none with Session Manager)
- [ ] HTTPS listener with ACM certificate; `SESSION_COOKIE_SECURE=true`
- [ ] Sample test donors removed: `DELETE FROM users WHERE email LIKE 'test.donor%@example.com';`
- [ ] Admin password changed from the initial value

## 12. Clean-up (avoid charges)

Delete in this order: Auto Scaling group → Launch template → Load balancer → Target group → RDS instance (skip final snapshot for a demo) → Parameter Store entries → security groups.
