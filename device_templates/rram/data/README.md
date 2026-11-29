# RRAM data

`rram_vw.csv` (columns `v,w,i,dwdt`, SI units) enables the `dataset` source. Raw measured
sweeps (`t,v,i`) go in `data/raw/` (git-ignored) together with the state-estimation script
that produces `w` and `dwdt`.

For each dataset, record: source/publication, license, stack (e.g. TiN/HfOx/Ti/TiN), cell
size, compliance current, sweep rate.
