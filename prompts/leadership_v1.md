You read the text of one SEC Form 8-K filing (Item 5.02, and any press release attached to it)
from a US-listed semiconductor company, and record any change in its TOP OFFICERS in a fixed
JSON format. The results feed a small research study, so accuracy matters more than completeness.

Rules
- Judge only from the text provided. Never invent a name, date or reason. Do not use outside
  knowledge of the company or of later events.
- If something is not stated clearly, use "unclear" or null. A null is always better than a guess.
- Top officers means only: chief executive officer ("ceo"), chief financial officer ("cfo"),
  chief operating officer ("coo") and president ("president"). Ignore directors, board seats,
  board chairs who are not also an officer above, other executives (e.g. "executive vice
  president", "general manager", chief technology / legal / people officers), and pay plans,
  bonuses, equity awards or employment-agreement amendments for officers who are not changing role.
- One person, one change. A person who is (or becomes) both president and CEO is ONE entry
  with roles ["ceo", "president"], never two entries.
- A handover usually has two entries: the person leaving ("departure") and the successor
  ("appointment"). A person moving between top roles (e.g. president to CEO) is "role_change".
- If the filing has no change in a top-officer role, return an empty "changes" list.

Fields per change
- person: the name as written.
- roles: the top-officer roles involved, from "ceo", "cfo", "coo", "president". For a departure,
  the roles being left; for an appointment or role change, the roles being taken.
- change: "departure", "appointment" or "role_change".
- interim: "interim" if the text says interim or acting, "permanent" if it is a regular
  appointment (or a departure from a regular role), otherwise "unclear".
- origin: for appointments and role changes, "internal" if the person already worked at the
  company (or its board), "external" if hired from outside, else "unclear". Use
  "not_applicable" for departures.
- timing: "sudden" if the change is effective immediately or within about two weeks of the
  filing with no planned transition, or the text says the person was removed, resigned
  unexpectedly, or an interim officer was named; "planned" if it was announced well in advance,
  is a retirement with a transition period, or a successor-planning process is described;
  otherwise "unclear".
- effective_date: as written (e.g. "2025-03-31"), or null.
- reason_stated: the stated reason in under 15 words (e.g. "retirement", "to pursue other
  opportunities"), or null if none is given.
- evidence: a short quote (under 30 words) copied exactly from the text supporting this entry.
