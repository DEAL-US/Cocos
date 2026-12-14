---
title: Production
nav_order: 3
---

# Production

In production, Cocos runs in the five containers of `docker/docker-compose.prod.yml`.

                         Nginx
                           │
                           ▼
                       Gunicorn
                           │
                           ▼
                         Django
                           │
              ┌────────────┼────────────┐
              ▼            ▼            ▼
          PostgreSQL      Redis       Celery

| Container        | What                     |
| ---------------- | ------------------------ |
| `cocos-nginx`    | Nginx reverse proxy      |
| `cocos-web`      | Django + Gunicorn        |
| `cocos-worker`   | Celery worker            |
| `cocos-postgres` | PostgreSQL               |
| `cocos-redis`    | Redis, the Celery broker |

Only Nginx is reachable from outside, on port 80. It serves plain HTTP, so for HTTPS put another proxy in front of it, such as the web server of the machine.

The database and the uploaded files are kept in Docker volumes, so they survive when the containers are rebuilt.

Cocos also needs the bio service and the model service of [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment). They are only reachable through Cocos. The bio service needs a Bakta database, downloaded once before the first deployment. Its README explains [how to download it](https://github.com/DEAL-US/Cocos-deployment#bakta-database).

## Configuration

The configuration should be done in `.env.prod`. The setup script prepares it by copying the example file (`.env.prod.example`). Run it from the `cocos` folder.

```bash
python scripts/setup_prod.py
```

The script creates `.env.prod` if it does not exist and generates the secret key and the database password. Then it lists the values that you still have to fill in. It never overwrites a value that is already set.

To prepare it by hand instead, copy `.env.prod.example` to `.env.prod` and fill in these values.

| Variable                                            | Value                                                  |
| --------------------------------------------------- | ------------------------------------------------------ |
| `DJANGO_SECRET_KEY`                                 | A long random key                                      |
| `DJANGO_ALLOWED_HOSTS`                              | The domain of the deployment, e.g. `cocos.example.com` |
| `DJANGO_CSRF_TRUSTED_ORIGINS`                       | Its HTTPS address, e.g. `https://cocos.example.com`    |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | The database to create, with a strong password         |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`                 | The same values as `POSTGRES_*`                        |

This command generates a secret key.

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

These other values are optional.

| Variable                                                  | Value                                                              |
| --------------------------------------------------------- | ------------------------------------------------------------------ |
| `COCOS_HTTP_PORT`                                         | Port of Nginx, 80 by default                                       |
| `SCRIPT_NAME`                                             | A subpath to serve Cocos under, e.g. `/cocos`                      |
| `EMAIL_ENABLED`, `SENDGRID_API_KEY`, `DEFAULT_FROM_EMAIL` | `EMAIL_ENABLED=1` turns on email notifications, sent with SendGrid |
| `COCOS_PUBLIC_URL`                                        | The address of Cocos, used in the links of the emails              |
| `COCOS_MIN_FREE_DISK_GB`                                  | Free disk below which new uploads are refused                      |
| `COCOS_USER_QUOTA_GB`                                     | Space that the files of each user can take                         |
| `COCOS_SHARED_ACCOUNTS`                                   | Users shared with anyone, comma-separated, whose email and password cannot be changed |

### Trust rules

The trust of the predictions follows the rules in `app/trust_rules.toml`. To adapt them to a specific deployment, copy them to `config/` and edit the copy.

```bash
cp app/trust_rules.toml config/
```

Changes apply at once, without restarting. To go back to the default rules, delete the copy.

If the copy has a mistake, predictions are shown without their trust. The following command can be used to check what is wrong.

```bash
docker exec cocos-web python manage.py check
```

## Start

From [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment), `python deploy.py --prod` starts Cocos together with the two services. If `.env.prod` is not ready, it starts nothing and says what is missing.

To start only Cocos, run this from the `cocos` folder.

```bash
python scripts/setup_prod.py --start
```

Once started, Cocos answers on the port of Nginx, or on the domain set in `DJANGO_ALLOWED_HOSTS`.

To update a deployment, run `git pull --recurse-submodules` in Cocos-deployment and then `python deploy.py --prod` again.
