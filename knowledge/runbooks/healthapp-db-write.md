# RB-HEALTH-DB: health data cannot be saved
datasets: healthapp
signals: savehealthdetaildata fail, saveonedetaildata fail, err_data_insert, bulksavedetailhihealthdata fail, uploadstaticstodb failed, insert fail

## Actions
- HDB-1 | Check free storage and database health on the device or service | impact: full storage is the most common cause | risk: none (read only)
- HDB-2 | Retry the failed upload batch after the database recovers | impact: no lost step / health data | risk: low
- HDB-3 | Report the app version and error code to the app team if failures continue | impact: a fix in the app | risk: none

## Confidence notes
Single failures are retried by the app. Act when failures repeat for many minutes.
