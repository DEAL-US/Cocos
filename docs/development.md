---
title: Development
nav_order: 2
---

# Development

The easiest way to develop Cocos is from [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment), which includes this repository and the services Cocos needs. The following commands clone the repository and start Cocos with a mock of the bio service, which answers at once with example results.

```bash
git clone --recurse-submodules https://github.com/DEAL-US/Cocos-deployment.git
cd Cocos-deployment
python deploy.py --mock
```

Cocos is then at `http://localhost:8080`. To use the real bio service instead, set `MOCK=false` in `.env` and follow the README of Cocos-deployment.

## Setup

To run the tests or Django outside Docker, prepare the environment once from the `cocos` folder.

```bash
python scripts/setup_dev.py
```

The script creates `.env` from `.env.example`, installs the Python and npm dependencies, and compiles the CSS.

## Development Stack

The development stack is in `docker/docker-compose.yml`.

| Container            | What                                                     |
| -------------------- | -------------------------------------------------------- |
| `cocos-dev-web`      | Django development server, at `http://localhost:8080`    |
| `cocos-dev-worker`   | Celery worker                                            |
| `cocos-dev-postgres` | PostgreSQL, reachable from this machine on port 5432     |
| `cocos-dev-redis`    | Redis, the Celery broker                                 |
| `cocos-dev-frontend` | Compiles the CSS again when a template or script changes |

The source code is mounted into the containers, so changes apply without rebuilding the image. The first build takes a while because of the machine learning dependencies.

`deploy.py` starts the stack, but it can also be started on its own from the `docker` folder. It needs the Docker network that it shares with the services.

```bash
docker network create cocos-network
cd docker
docker compose up
```

Without the bio service, assembly and annotation jobs fail. Without the model service, the models that run in it fail too.

## Environment Variables

The default values of `.env` work for development without changes. These are the ones you are most likely to change.

| Variable             | What                                                                          |
| -------------------- | ----------------------------------------------------------------------------- |
| `MOCK`               | `true` sends the jobs to the mock of the bio service, `false` to the real one |
| `DB_HOST`            | Database for Django on this machine. The containers use their own value       |
| `MODEL_SERVICE_BASE` | Address of the model service                                                  |
| `DJANGO_DEBUG`       | With `1`, emails are printed to the console instead of sent                   |

## Testing

`requirements-dev.txt` adds the test tools to `requirements.txt`.

```bash
pip install -r requirements-dev.txt
```

The tests need the PostgreSQL of the development stack, but not the services, Redis or Celery. Run them from the `app` folder.

```bash
python manage.py test                # all of them
python manage.py test notifications  # those of one app
```

To measure the coverage, run this.

```bash
python -m coverage run --source=. --omit="*/migrations/*,*/tests/*,manage.py,app/wsgi.py,app/asgi.py,core/testing.py" manage.py test
python -m coverage report
```

`coverage report` prints a summary per file in the terminal. For a report you can browse, run `python -m coverage html`, which writes it to `app/htmlcov/`.
