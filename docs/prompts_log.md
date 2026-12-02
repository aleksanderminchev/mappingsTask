# Prompts log (verbatim, in order)

Raw material for the README section "Prompts used, starting with the initial prompt". Append every new user prompt below.

---

## Session 1: planning (2026-12-02)

### Prompt 1 (initial prompt)
```
Create a list of steps to Execute this assignment https://you.ashbyhq.com/Infinite%20Lambda/assignment/b4580d93-8328-4e7c-bfc1-81a9f89dfedf save it in a .MD file for context reuse when starting the LLM here. Make it so that the agent/llm follows and executes every step one after another.
1. Understand the XML (no code yet
2. Compare with Jaffle Shop
3. Plan the design (ask it to wait for your approval)
4. Parser and graph
5. Expression translator (on its own, because this is where most bugs will be)
6. SQL generation and dbt output
7. Validate against the reference
8. Review the converter as a skeptical senior engineer. Where is it most likely to produce SQL that is wrong but looks right? Think about join types, lookup semantics where several rows match, aggregation with no group-by ports, NULL behaviour in expressions, data type casting, and sorter or router behaviour. Add failing or xfail tests that document these cases.
9.9. README

Draft README.md with these sections: How to run, Assumptions and not handled, Where output is likely wrong, Where the agent got things wrong (leave this for me to fill in), Prompts used (leave this for me to paste), and Process outline. Base it on what we actually built and the docs/ files. Keep it short and factual.
Improve the step promps after going though a review of the requirements on the page I supplied. Note down any inconsistencies with what i have give you as step instructions, Add any if you deem necessary. DOnt make code for right now. Just engage in planning the work process
```

### Prompt 2
```
Also in teh execution plan mark down when a step is down also remember that there is a max 4 hour investement into the project so not everything has to be implemented add a priority into the projecft as well.
```

### Prompt 3
```
Dont set a max time limit on a step but during the XML understanding phase also put in what is needed and prioritize the most important. Treat the entire thing as a chain of steps to do also. In the original( create a .MD file of the original project task so you can use it as a reference) tassk requirement it is stated taht not everything has to be implemented only the most important and accuracy is needed
```

### Prompt 4
```
<pasted the original assignment text — see ASSIGNMENT.md §A>
Orignal assignment  text.
```

### Prompt 5
```
Read Assingment.MD check if something is missing in Execution plan.MD. Create a linter if possible which can find general SQL dbt issues which can happen with the conversion.
```

### Prompt 6
```
Add as linting rules best practises for the dbt models as well.
```

### Prompt 7 (sent after interrupting the previous request)
```
Add as linting rules best practises for the dbt models as well. Revert teh changet to the referrence project. I dont want you to do any changes to the reference projects themselves/
```

## Session 2: execution

### Prompt 8
```
Read ASSIGNMENT.md and EXECUTION_PLAN.md, then execute Step 1
```

### Prompt 9
```
 There is a repo clonned in So double check you are wrong on that, Again time is imagine this how long would a normal development process would take dont use the system clock.  Keep any paswords, secrets out of docs.  For step 2 i think i have to use the newer Jaffle Shop for staging and to fill in the tables while the reference project creates dbt models with CSV so its just an example project that basicly i have to achieve a simillar solution. Please verify the seeds and the dbt models of the reference project if they are correct. Simillar result should be achieved here as well.
```

### Prompt 10
```
I would still reduce the time for the steps by about 50% since i would like to get through all of them in terms of completing some implementation and verifying it. Procceed to
```

### Prompt 11
```
Am i wrong but shouldnt it just make dbt models based on Build a converter, in any language you choose, that reads a PowerCenter mapping XML and produces an equivalent dbt model. My question is data inside required part of the task?
```

### Prompt 12
```
so using https://github.com/dbt-labs/jaffle-shop is not required to run the project only to test out the if the xml converter works properly and gets all the fields correct?
Tell me which swaps you ahve to do for 1.,2. Repeat shared steps, 3. Give me a list of the enriched tables and i can see if it is required. 4. Yes, 5. Yes.
```

### Prompt 13
```
1. Why are subtotal and subtotal_cents flipped??? same goes for the rest?
2.A option
3. Not sure if we need the enriched tables do they provide needed information for the main tables?
```

### Prompt 14
```
1. So if i undestand correctly subtotal_cents in the final wil be equal to subtotal/100, and subtotal should also be in its own data column. ANd the xml column which is subtotla_cents shouldnt be subtotal same goes for the rest.?
3. Give basic checks to the enriched tables, mark them converted but no reference to check againts
```

### Prompt 15
```
1. Follow te connectors and print/give a warning for each one. Make sure when a value goes into a target column with a different name to give that warning. Implement the type review warnings as well
[pasted spec] the value and the column are different kinds (text, number or date/time); the column has fewer decimal places than the value (scale is lost); text is longer than the column's length.
Don't warn on whole-number precision for double ports or for integer values going into narrower integer columns, because that creates noise and real overflows already fail the model. Never change the SQL because of these warnings. Use the same REVIEW format as the cross-wiring warning, naming the port, the target column and both types. Add tests on a small XML with different names, covering each rule plus a case that must not warn. Then run it on the sample and list the warnings. I expect PERISHABLE_SALES_FLAG and HIGH_VALUE_ORDERS to be flagged, so tell me if anything else is flagged or if either is missing.
```

### Prompt 16
```
Proceed to step 5
```

### Prompt 17
```
Continue to step 6? DO you have to do prepared statements for this sql models so that inputting sql in the converter  data a sql statement potentially destroying the conversions or doing more daamge?
```

### Prompt 18
```
Proceed to step 7
```

### Prompt 19
```
Proceed to step 8
```

### Prompt 20
```
Proceed to step 9
```

### Prompt 21
```
Run a security analysis as well on the converter if anything in that area can be missed.
```

### Prompt 22
```
Add how to run sections on differnt machines ( linux, windows) and different terminals. Add a python version as well.
```

### Prompt 23
```
Apply the converter fixes for general XML issues similar to mismatched column names, and dbt contracts, vars, require-dbt-version
```
