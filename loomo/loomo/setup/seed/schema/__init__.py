"""Schema-driven layer of the Loomo demo seeder.

`registry`    reads schema/db_schema.json and classifies every DocType
`coverage`    compares a live site against the reference counts in that file
`master_gen`  generates records for the DocTypes the schema fully describes

The split exists because the schema is sufficient for roughly half the DocTypes and
categorically insufficient for the other half. See registry.classify() for the rule and
`checks/README.md` for the failure modes that motivated it.
"""
