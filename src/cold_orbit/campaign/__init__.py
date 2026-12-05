"""The campaign layer: flying the Solar System between missions (docs/campaign-rules.md).

Like the tactical engine, it is pure: `apply` clones the state and never mutates its
input, every effect is a `CampaignEvent`, and every number is in `config/campaign/`.
"""
