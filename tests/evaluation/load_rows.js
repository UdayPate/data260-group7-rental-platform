// Run by `docker compose run --rm benchmark-rows` (mongosh, database xenia): load the five saved benchmark
// rows into evaluation_results without rerunning the benchmark. An upsert per configuration, so running it
// twice changes nothing.
const rows = JSON.parse(require('fs').readFileSync('/results/evaluation_results.json', 'utf8'))
for (const row of rows) {
  db.evaluation_results.replaceOne({ configuration: row.configuration }, row, { upsert: true })
}
print(`${rows.length} benchmark rows loaded into evaluation_results: ${rows.map((r) => r.configuration).join(', ')}`)
