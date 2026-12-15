# ADR-005 — Təklif olunan artifact contract-ları (komanda təsdiqi gözlənilir)

- **Status:** Təklif (komandanın təsdiqi gözlənilir)
- **Əlaqəli:** PDF §8.0 (s. 17), §8.3 Polad, §8.4 Samur, §8.1 Tural

PDF run qovluğunun strukturunu verir, amma UI üçün lazım olan bəzi faylların formatını təyin etmir. Əli aşağıdakıları
**təklif edir**; backend daha geniş formaları da qəbul edir (bax `docs/ali/integration_contracts.md`), ona görə bu təkliflər
teammate-lərin interfeysini dəyişmir.

| Fayl | Sahibi | Təklif |
|------|--------|--------|
| `curves/iv_transfer.csv`, `curves/iv_output.csv` | Polad | sütunlar `vgs, vds, i_ref, i_pred` — V və A; işarəli cərəyan |
| `curves/gst.csv` | Tural | `vx` + bir və ya bir neçə törəmə sütunu |
| `curves/cv.csv` (P1) | Polad | `vgs` + tutum sütunları (F), proqnoz sütunlarının adında `pred` |
| `metrics.jsonl` | Polad | hər sətir bir epoch: `epoch` (1-dən başlayan, tamamlanmış epoch sayı), `train_loss`, `val_loss`, `lr`, `time_s` |
| `agent_trace.jsonl` | Ruslan | run qovluğunda; hər sətir bir tool çağırışı (`tool`, `arguments`, `observation`, `status`, `timestamp`) |
| `backups/manifests/<run_id>.json` | Əli (server skripti) | ADR-004 |

Replay rejimi tool trace-i yalnız `agent_trace.jsonl` mövcud olduqda göstərir; yoxdursa bunu açıq deyir və heç nə uydurmur.
