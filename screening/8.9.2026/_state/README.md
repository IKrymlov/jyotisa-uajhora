# 8.9.2026/_state — стан цих знімків

Незмінні знімки випуску 8.9.2026 (28.11.2026) і їх порівняння з еталоном `etalon-8.0`. Причини різниць — `explained.toml`, звіт зі знімками — `regression/8.9.2026/`.

```
python screening/8.9.2026/_state/state.py where      етап і що тримає наступний крок
python screening/8.9.2026/_state/state.py gates      перевірки
python screening/8.9.2026/_state/state.py run all    прогнати їх (програма не запускається)
python screening/8.9.2026/_state/state.py audit      чи ціла база
```

Межі правлять у `scope.toml` на етапі «Межі»; `SCOPE.md` — вони ж для читання; `state.sql` — база текстом. Рушій спільний: `screening/state/engine`.
