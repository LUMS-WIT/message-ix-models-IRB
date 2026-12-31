"""MESSAGEix-Pakistan: a one-node national energy model.

There is one base, an input workbook. A scenario is a YAML file that lists what differs from
the base; long tables are in CSV files next to it. To run a scenario,
:func:`.energy.run.run_one`:

1. reads the base into the database, once (:mod:`.energy.build`),
2. copies it and applies each module in :data:`.energy.modules.ORDER`,
3. checks the scenario, solves it, and checks the results (:mod:`.energy.checks`),
4. writes the results and, on request, a report in the IAMC format.

The scenario has the same name in the database and in the output files, so that a result
can always be traced to its settings.
"""
