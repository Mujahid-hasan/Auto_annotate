| Code | The question it answers | Our requirement | What we actually got |
| --- | --- | --- | --- |
| B1 | Of the machines our fast detector missed, how many did the AI find from the photo alone? | at least 80 out of 100 | 34 of 39 (87%) |
| B2 | Of the wrong objects we checked, how many did the AI wrongly accept as a telehandler? | at most 2 out of 100 | 0 of 23 |
| B3 | Of the real machines, how many survived the second check instead of being thrown away? | at least 98 out of 100 | reported 100% |
| B4 | How many candidate boxes per photo? | at most 6 | 4.55 |
| B5 | How much work are we dumping on a person? | at most 30% of photos needing a person | about 2 boxes per photo — not met |
| B6 | If we send the whole photo without slicing, does it find anything? If not, the configuration is broken. | a whole-photo score of 0 is a failure | telehandler: 0 of 47; mixer was fine |