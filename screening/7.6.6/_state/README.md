# 7.6.6/_state — стан цих знімків

Незмінні знімки оригінальної Jagannatha Hora 7.66 (29.11.2026). З них зібрано частину еталона `etalon-8.0`.

```
python screening/7.6.6/_state/state.py where      етап і що тримає наступний крок
python screening/7.6.6/_state/state.py gates      перевірки
python screening/7.6.6/_state/state.py run all    прогнати їх (програма не запускається)
python screening/7.6.6/_state/state.py audit      чи ціла база
```

Межі правлять у `scope.toml` на етапі «Межі»; `SCOPE.md` — вони ж для читання; `state.sql` — база текстом. Рушій спільний: `screening/state/engine`.
