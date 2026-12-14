---
title: Inventory Desk
emoji: 📦
colorFrom: indigo
colorTo: gray
sdk: docker
app_port: 7860
pinned: false
---

# Inventory Desk (Team BlackBox, TBO VoyageHack)

Pre-buy decisions for hotel rooms and air seats: demand ranges, what to buy on which contract
and how much within a budget and a risk limit, then monitoring, releases and stress tests.

**Open the app at the direct address** (`https://<owner>-<space>.hf.space`), not inside the
Hugging Face page: the sign-in cookie is not sent inside the embedded frame.

Sign in as `viewer`, `buyer` or `approver` with the demo password the team shares.

Data: the planning screens run on a SYNTHETIC TBO-like world; model leaderboards cover real
public data and synthetic tasks, each labelled. Nothing here is TBO data. The fare outlook
needs the US airfares data, whose licence (research and education use only) does not allow
redistributing it here, so that screen says it is unavailable.

The first request after the Space wakes up takes about a minute while the models load.
