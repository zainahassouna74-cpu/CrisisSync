# Study of Gaza areas, common problems and priorities

Reviewed on 26 December 2026. Reports in the database stay **synthetic**; this study decides only the list of areas, the kinds of problems, their priority, and how the demo reports are spread.

## What the sources say

| Problem | Finding | Source |
| --- | --- | --- |
| Displacement | About 1.6 million people in 1,721 sites (October 2026) | [1] |
| Flooded tents | 811 sites with about 899,000 people at risk of flooding; 74% of site contacts reported rainwater collecting, 67% no drainage channels | [1] |
| Damaged tents | Shelters damaged or destroyed at 510 sites in six days (2 to 7 December 2026) | [1] |
| Where the storm hit | Almost half of those sites in Khan Younis governorate, and 22% in Al Mawasi | [1] |
| Sewage | Seen in streets around 61% of 1,644 sites (April 2026); stormwater ponds in Sheikh Radwan and Abu Rashed close to overflowing (December 2026) | [2] [1] |
| Rodents and pests | Often visible in 81% of sites | [2] |
| Skin disease | The report gives two figures: 81% of sites, and nearly two thirds | [2] |
| Waste | Piled up in 56% of sites | [2] |
| Hunger | 1.4 million people, 67% of the population, in crisis or worse (IPC phase 3 or above) | [3] |
| Children without parents | More than 58,000 lost one or both parents; about 17,000 alone or separated (early 2024 estimate) | [4] |

## What we decided

**Always High priority** (project decision, supported by the table): flooded tents, damaged tents and shelters, sewage reaching tents or homes or mixed with rain, hunger, contagious skin disease, and orphans or children without family. These are `POLICY_PATTERNS` in `backend/services/classifier.py`. The base score is 8.5, or 10 when life is in danger now. A small problem ("a small hole in the tent"), a negated one ("no flooding"), or one that has not happened yet keeps the model's normal result.

**Rodents, waste and water** are very common, so they keep a level that depends on the report: a bite or an outbreak is High, a slow build-up is Medium.

**17 kinds of problems.** Two were added after this study: orphans and children without family, and contagious skin disease.

**12 areas** in `data/places.json`: Beit Lahia, Jabalia, Beach, Gaza City, Nuseirat, Bureij, Maghazi, Deir al-Balah, Khan Younis, Khan Younis Mawasi, Rafah Mawasi and Rafah. Camp and neighborhood names are real; most landmarks ("shelter school 3") are invented. The team should check the neighborhood names. Rafah city has no demo reports, because the December sources describe services in the other governorates.

**Demo data:** 75 incidents and 452 reports. Tent, flood and sewage incidents are concentrated in Khan Younis and Al Mawasi, following source [1]. The other shares are our estimate, not a statistic.

## Sources

1. OCHA, [Humanitarian Situation Report, 10 December 2026](https://www.ochaopt.org/content/humanitarian-situation-report-10-december-2026)
2. OCHA, [Humanitarian Situation Report, 17 April 2026](https://www.ochaopt.org/content/humanitarian-situation-report-17-april-2026)
3. WFP, [Food security and child nutrition crises persist in Gaza](https://www.wfp.org/news/food-security-and-child-nutrition-crises-persist-gaza-despite-fragile-gains-due-increased), July 2026
4. Al Jazeera citing UNICEF, [Gaza's orphaned children](https://www.aljazeera.com/news/2026/8/1/marathon-shines-light-on-gazas-orphaned-children-and-humanitarian-crisis), 1 August 2026; the 17,000 estimate is UNICEF, February 2024
