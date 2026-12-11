# Configuration of a Deployment

Files placed in this folder replace the defaults of Cocos for this deployment, and Git ignores them. Cocos reads them while it runs, so a change applies without restarting or rebuilding.

| File               | What it changes                                                    |
| ------------------ | ------------------------------------------------------------------ |
| `trust_rules.toml` | The trust rules of the predictions, with their thresholds and texts |

To change the trust rules, copy the default ones here and edit the copy. Delete the copy to go back to the defaults.

```bash
cp app/trust_rules.toml config/
```

If the copy has a mistake, predictions are shown without their trust until it is fixed. `python manage.py check` says what is wrong (see [Trust rules](../docs/production.md#trust-rules)).
