# Deploy Xenia on one AWS EC2 server

This puts the whole Docker stack (the same `docker-compose.yml` we run locally) on one Ubuntu server, so anyone
can open the app at `http://<public-ip>`. It takes about 45 minutes, most of it waiting for the first build.
Approved by the TA. Commands in grey boxes are copy-paste; **what you should see** follows each step.

**How it works:** the frontend's nginx is the only door. It serves the app on port 80 and passes
`/api/user/...`, `/api/property/...`, `/api/booking/...`, `/api/messaging/...`, `/api/review/...`,
`/api/analytics/...` and `/api/ai/...` to the matching service, including the live WebSockets. So only port 80
(plus 22 for SSH) is open to the internet. The service ports 8001–8007 stay closed.

**Cost:** a `t3.xlarge` costs roughly $0.17 per hour while it runs (about $4 a day). Stopped, you pay only
for the 30 GB disk, about $2.50 a month. **Stop the instance when nobody is using it** (step 9).

---

## 1. Set a billing alert (5 minutes, do this first)

1. Sign in to <https://console.aws.amazon.com>. In the search bar at the top type **Budgets** and open
   **Billing and Cost Management → Budgets**.
2. Click **Create budget** → **Use a template (simplified)** → **Monthly cost budget**.
3. Budget name `xenia-20`, **Budgeted amount** `20`, **Email recipients**: your email. Click **Create budget**.

**You should see:** the budget `xenia-20` in the list with amount $20.00. AWS emails you when actual spend
reaches 85% and 100%, and if the forecast goes over.

## 2. Launch the server

1. Top right of the console, pick a **region** and remember it. **US West (Oregon) us-west-2** is fine.
2. Search **EC2** → **Instances** → orange **Launch instances**.
3. **Name:** `xenia`.
4. **Application and OS Images:** click **Ubuntu**, then choose **Ubuntu Server 24.04 LTS (HVM), SSD Volume Type**,
   architecture **64-bit (x86)**.
5. **Instance type:** `t3.xlarge` (4 vCPU, 16 GiB memory). Type it in the search box of the dropdown.
6. **Key pair (login):** **Create new key pair** → name `xenia-key`, type **RSA**, format **.pem** → **Create key pair**.
   The browser downloads `xenia-key.pem`. Keep it safe (it is the only key to the server) and **never commit it**.
7. **Network settings** → **Edit**:
   - **Create security group**, name `xenia-sg`.
   - Rule 1 (already there): type **ssh**, port 22, source type **My IP**.
   - **Add security group rule**: type **HTTP**, port 80, source type **Anywhere** (0.0.0.0/0).
   - Optional, for "Connect in the browser" (step 4b): **Add security group rule**, type **ssh**, source type
     **Custom**, and in the source box type `ec2-instance-connect` and pick the
     `com.amazonaws.<your-region>.ec2-instance-connect` prefix list.
   - Do **not** add 8001–8007, 3306, 9092, 27017 or 6379. Nothing else should be open.
8. **Configure storage:** `30` GiB, **gp3**.
9. Click **Launch instance**, then **View all instances**.

**You should see:** the instance `xenia` with **Instance state: Running**, and after 1–2 minutes **Status check:
3/3 checks passed** (refresh).

**Then attach an Elastic IP (required).** Without one, the address changes every time the server is stopped and
started, and everyone would need the new address (and new JMeter settings) each time.

1. EC2 → left menu **Network & Security → Elastic IPs** → **Allocate Elastic IP address** → **Allocate**.
2. Select the new address → **Actions → Associate Elastic IP address** → **Instance:** `xenia` → **Associate**.

**You should see:** EC2 → Instances → `xenia` now shows that address as its **Public IPv4 address** and as its
**Elastic IP addresses**. This guide calls it `<public-ip>`; it never changes. It costs about $0.005 per hour,
also while the instance is stopped. **Release** it (Actions → Release) only when the project is over.

## 3. (Windows only) Fix the key file's permissions

SSH refuses a key that other Windows users can read ("UNPROTECTED PRIVATE KEY FILE"). In **PowerShell**, in the
folder with the key (usually `Downloads`):

```powershell
cd $HOME\Downloads
icacls.exe xenia-key.pem /reset
icacls.exe xenia-key.pem /grant:r "$($env:USERNAME):(R)"
icacls.exe xenia-key.pem /inheritance:r
```

**You should see:** `Successfully processed 1 files` three times. (macOS or Linux: `chmod 400 xenia-key.pem`.)

## 4. Connect to the server

**a) SSH from your laptop** (PowerShell, Terminal, or Git Bash):

```bash
ssh -i xenia-key.pem ubuntu@<public-ip>
```

Type `yes` the first time. **You should see** a welcome text ending in a prompt like `ubuntu@ip-172-31-5-9:~$`.

**b) Or in the browser:** EC2 → Instances → select `xenia` → **Connect** → tab **EC2 Instance Connect** →
user name `ubuntu` → **Connect**. A terminal opens in a new tab with the same prompt. (It needs the optional
`ec2-instance-connect` rule from step 2.7.)

Every command from here on runs **on the server**, in that terminal.

## 5. Install Docker (the setup script)

```bash
git clone https://github.com/UdayPate/data260-group7-rental-platform.git
cd data260-group7-rental-platform
bash scripts/aws-setup.sh
```

If the repository is private, `git clone` asks for a user name and password: use your GitHub user name and a
**personal access token** (GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic) →
Generate, scope `repo`) as the password.

**You should see** (after 1–2 minutes) `Done. Docker: Docker version ...`, a `Compose: Docker Compose version ...`
line, a `Swap: 2.0Gi` line, and "LOG OUT AND BACK IN". Do that: type `exit`, then connect again (step 4).

## 6. Start the app

```bash
cd data260-group7-rental-platform
docker compose up -d --build
```

The first time it builds every image: **10–20 minutes**, with lots of output. That is normal (see
troubleshooting). Later starts take under a minute.

**You should see** the build end with lines like `✔ Container xenia-frontend  Started`. Then:

```bash
docker compose ps
```

**You should see** about 20 containers, each **running** or **running (healthy)**: kafka, mysql, mongo, redis,
user-service, property-service, booking-service, booking-worker, messaging-service, review-service, ai-service,
ai-chair, ai-parser, ai-matcher, ai-risk, ai-fairness, ai-explanation, analytics-service, frontend. A service
still "starting" becomes healthy within a minute or two; run the command again. (`jwt-secret`, `kafka-init` and
`mysql-users` are one-time jobs that finish and are not listed.)

Then put the 50-request benchmark rows back on the AI dashboard (a fresh server has none):

```bash
docker compose run --rm benchmark-rows
```

**You should see** `5 benchmark rows loaded into evaluation_results: ...`.

## 7. Open it

In your browser go to **`http://<public-ip>`**. Type the `http://` yourself: there is no `https`.

**You should see** the Xenia home page. Click **Log in**: the demo accounts are listed under the form, all with
password `demo1234` (guest `alex.chen@example.com`, host `maya.ortiz@example.com`, admin `admin@example.com`).
Check one search, one booking, one Forum debate and the dashboards. Then, on the server:

```bash
bash scripts/check.sh          # PASS / FAIL for every container, service, Kafka topic and consumer group
```

To give every dashboard data (a fresh server has no activity yet), run `bash scripts/reset-demo.sh` and type `yes`.
It deletes and reseeds the data, so only do this before real use. It is the only safe way to reset. For the demo itself, follow
[demo-runbook.md](demo-runbook.md).

---

## 8. Troubleshooting

| What you see | Why | Fix |
|---|---|---|
| The page never loads ("took too long to respond") | Port 80 isn't open, or the IP is wrong | EC2 → Instances → `xenia` → **Security** tab → the security group → **Edit inbound rules**: there must be HTTP, port 80, source 0.0.0.0/0. Check you are using the Elastic IP from step 2. Use `http://`, not `https://`. |
| "This site can't be reached" right after `up` | The frontend isn't up yet | `docker compose ps`: wait until `frontend` is running. |
| SSH: "Connection timed out" | Your IP changed (new Wi-Fi, campus) | Edit the SSH rule's source to **My IP** again. |
| SSH: "UNPROTECTED PRIVATE KEY FILE" | Windows key permissions | Step 3. |
| `permission denied ... docker.sock` | You didn't log out after the setup script | `exit` and connect again. |
| `docker compose ps` shows **Restarting**, or containers keep stopping | Usually out of memory | `free -h` (with 16 GB and 2 GB swap there should be several GB free). `sudo dmesg -T \| grep -i -E "killed process\|out of memory"` shows OOM kills. Make sure the type is `t3.xlarge` (EC2 → Instances, column "Instance type"); to change it: stop the instance, **Actions → Instance settings → Change instance type**, start. Then `docker compose up -d`. For any other service: `docker compose logs --tail 50 <service>` shows the error. |
| The first build seems stuck for minutes | Normal: npm and pip download a lot, and the frontend build is quiet | Wait up to 20 minutes. If it really stopped (an error), run the same command again: finished steps are cached. |
| "no space left on device" | Disk full (old images after many rebuilds) | `docker image prune -f` and `docker builder prune -f` (keeps the data). |
| Logging in fails or pages show "Couldn't load" | A service is down | `docker compose ps`, then `docker compose logs --tail 50 user-service` (or the one that's down), and `docker compose up -d`. |
| Live calendar or The Forum stays "Connecting" | The WebSocket can't get through | `docker compose logs --tail 50 frontend` and the matching service (`property-service` or `ai-service`). |

## 9. Stop, start, and update

- **Stop** (end of the day): EC2 → Instances → select `xenia` → **Instance state → Stop instance**. Never
  **Terminate**: that deletes the server and its data. The data is kept while stopped.
- **Start:** **Instance state → Start instance**. The containers start by themselves within about 2 minutes
  (check with `docker compose ps`). The address stays the same, thanks to the Elastic IP (step 2).
- **Get the latest code** (after someone pushes):

  ```bash
  cd data260-group7-rental-platform
  git pull
  docker compose up -d --build
  ```

  This rebuilds only what changed and keeps all data. **Never run `docker compose down -v` by hand.** It deletes
  all the data (bookings, debates, dashboards). The only safe way to reset is `bash scripts/reset-demo.sh`.
  `docker compose down` without `-v` is safe.

## 10. JMeter against the server

Run JMeter on your laptop and point it at the server through port 80. The plan takes the address and paths as
properties, so nothing in it needs editing. `tests/performance/aws.properties` sets every request to
`http://<host>/api/<service>/...`, and `tests/performance/data-demo/` holds logins, listings and searches that
exist in the server's demo data:

The short way, on a laptop with JMeter installed (`tests/performance/README.md`, "Install JMeter"):
`bash scripts/run-jmeter-aws.sh <public-ip>`. It prints throughput, average, p95 and error %, and saves an HTML report
in `tests/performance/results-aws/<timestamp>/`. The same run by hand:

```bash
jmeter -n -t tests/performance/xenia_load.jmx -q tests/performance/aws.properties \
  -Jhost=<public-ip> -Jdata_dir=tests/performance/data-demo \
  -Jthreads=20 -Jduration=60 -Jsearch_pct=100 -Jbooking_pct=0 -Jai_pct=0 \
  -l aws-search.jtl
```

**You should see** a summary line every 30 seconds ending with `Err: 0 (0.00%)`. Searches change nothing. Bookings
(`-Jbooking_pct`) and AI requests (`-Jai_pct`) create real reservations and debates in the server's demo data, so
run them only when that is acceptable (or before resetting the data). Keep the thread count modest: the server and
the database are one machine.
