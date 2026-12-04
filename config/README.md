# Configuration of this deployment

Files placed here replace the defaults of Cocos, and Git ignores them. Cocos reads them while it
runs, so a change applies without restarting or rebuilding.

| File               | What it changes                                                          |
| ------------------ | ------------------------------------------------------------------------ |
| `trust_rules.toml` | The rules of the trust of the predictions: thresholds, judgements, texts |

To change the trust rules, copy those of Cocos and edit the copy:

```bash
cp app/trust_rules.toml config/
```

Delete the copy to go back to the rules of Cocos. If the copy has a mistake, the predictions are
shown without their trust until it is fixed; `python manage.py check` (in Docker,
`docker compose exec web python manage.py check`) says what is wrong.
