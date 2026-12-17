# Alaska Construction Intelligence

The City and Borough of Juneau collector searches the latest 90 local calendar days by official issue date. It accepts new residential and commercial buildings with matching work classes and Issued or Complete status. Repair, remodel, utility, right-of-way, trade and legacy conversion records are excluded.

Source health distinguishes the latest issue across all guest search results from the latest qualifying building permit. A jobsite and municipality come only from a public search address marked Location. The collector never opens the participant-only Contacts or Locations tabs. Residential subtype, units and contractor remain unknown. First observation records when the feed acquired a permit, including older issues added during backfill.

- [Dashboard](https://destrynielsen-maker.github.io/Alaska_Construction_Intelligence/)
- [Permit JSON](https://destrynielsen-maker.github.io/Alaska_Construction_Intelligence/data/permits.json)
- [Permit CSV](https://destrynielsen-maker.github.io/Alaska_Construction_Intelligence/data/permits.csv)
- [Source health](https://destrynielsen-maker.github.io/Alaska_Construction_Intelligence/data/sources.json)
- [Source health CSV](https://destrynielsen-maker.github.io/Alaska_Construction_Intelligence/data/source-health.csv)
- [New construction RSS](https://destrynielsen-maker.github.io/Alaska_Construction_Intelligence/feeds/new-construction.xml)

Read source health for the latest official issue date, last collection attempt, and last successful refresh. The dashboard shows issuer-level coverage. Stable identities use state, issuing jurisdiction, and the official permit number.

Pull requests run read-only source checks. Production runs persist retained data and report collection failures without clearing history.
# Ketchikan Gateway Borough planning report intake

The [Borough planning index](https://www.kgbak.us/1215/Planning-Activity-Reports)
links monthly PDF reports. Review the commission and administrative case table
against each PDF edition. Append the reviewed observations to
`data/ketchikan-planning-intake.json` with the report URL, PDF SHA-256, page
count and reconciled case count. Keep earlier editions when a case is updated.
Meeting and administrative decision dates retain their distinct meanings.

Pages republishes those reviewed observations alongside the existing Alaska
dashboard. The separate planning CSV and JSON carry agency case numbers and
page-level evidence. A reviewer adds new editions. The scheduled workflow
validates and republishes the accepted file.

# City of Wasilla land-use approval intake

The [Wasilla Planning Commission archive](https://cityofwasilla.civicweb.net/Portal/MeetingInformation.aspx?Id=5002)
publishes administrative approval ledgers in its meeting packets. Compare each administrative subtotal,
permit ID and administrative decision date before appending a reviewed packet to
`data/wasilla-planning-intake.json`. Record its printed date window, PDF SHA-256 and log page.
Preserve prior ledgers and a blank site when the City omits it.

The separate planning exports include residential, subdivision and commercial approvals. The intake
reconciles all administrative rows before leaving temporary signs and temporary uses out of the exports.
Commercial tenant approvals can concern existing buildings. The dashboard reports the reviewed windows.
The City land-use program has a separate scope from Borough decisions and structural permits.
The scheduled workflow republishes reviewed packets without fetching new editions.
