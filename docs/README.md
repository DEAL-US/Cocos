---
title: Home
nav_order: 1
permalink: /
---

# Cocos Documentation

Cocos brings antimicrobial resistance prediction models to the clinicians who could use them. These guides explain how to run it, how to add new models and steps to it, and how it describes everything in RDF.

| Guide                                              | What                                                                                     |
| -------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| [Development](development.md)                      | Setting up a development environment and running the tests                               |
| [Production](production.md)                        | Deploying Cocos on a server and configuring it                                           |
| [Extending Cocos](extending.md)                    | Adding prediction models, annotation parsers, processing steps and trust rules           |
| [Semantic Layer](semantic-layer.md)                | The AMRF profile, the discovery of models, the public registry and the RDF of samples    |
| [Competency Queries](competency-queries/README.md) | SPARQL queries that check the requirements of the semantic layer, with their results     |

The bio service, the model service and the script that starts them together with Cocos are documented in [Cocos-deployment](https://github.com/DEAL-US/Cocos-deployment).

## Try Cocos

A public deployment runs at [gin.us.es/cocos](https://gin.us.es/cocos/). To try it without creating an account, log in with the user `test_user` and the password `testingtesting`. This account is shared, so anyone using it can see the samples uploaded with it. Please do not upload private data.
