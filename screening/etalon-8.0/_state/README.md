# etalon-8.0/_state — стан цих знімків

Еталон «7.66 + 8.0»: кожен екран — точна копія з `8.0.0` або `7.6.6`. Що й звідки взято — [README.md](../README.md) і `sources.csv`.

```
python screening/etalon-8.0/_state/state.py where      етап і що тримає наступний крок
python screening/etalon-8.0/_state/state.py gates      перевірки
python screening/etalon-8.0/_state/state.py run all    прогнати їх (програма не запускається)
python screening/etalon-8.0/_state/state.py audit      чи ціла база
```

Межі правлять у `scope.toml` на етапі «Межі»; `SCOPE.md` — вони ж для читання; `state.sql` — база текстом. Рушій спільний: `screening/state/engine`.
