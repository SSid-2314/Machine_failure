# Data attribution and transformation

Narjes Davari, Bruno Veloso, Rita Ribeiro and Joao Gama. **MetroPT-3 Dataset**, UCI Machine Learning Repository. [Dataset](https://archive.ics.uci.edu/dataset/791/metropt%203%20dataset) · [DOI 10.24432/C5VW3R](https://doi.org/10.24432/C5VW3R) · [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/).

The included CSV and benchmark results are adapted from this source. The creators have not endorsed this application. The original ZIP remains at [UCI](https://archive.ics.uci.edu/static/public/791/metropt+3+dataset.zip). The ZIP contains sensor data and a description with incident reports. To rebuild, save that ZIP as metro.zip in the project folder and run the following.

```sh
python prepare_metro.py metro.zip
python train.py
```

The converter checks the original archive hash, loads 1,516,948 readings, aggregates by completed hour, suppresses sensor readings for hours with fewer than 288 observations and adds event and offline indicators. There are 5,116 hourly slots. 4,107 met this count criterion. It cannot detect every frozen measurement or irregular interval. The source does not require timezone conversion for the benchmark and the displayed clock is the original recorded time. The asset name is a display label.

| CSV field | Source and aggregation |
| --- | --- |
| pressure_bar | Mean TP3 |
| oil_temp_c | Mean Oil_temperature |
| current_a | Mean Motor_current |
| load_fraction | Mean DV_eletric |
| inlet_bar | Mean TP2, compressor pressure |
| discharge_bar | Mean DV_pressure |
| current_sd | Hourly sample standard deviation of Motor_current |
| pressure_min | Minimum TP3 |

An hour stamped 04:00 contains observations from 03:00 up to but excluding 04:00. Failure onset and end are rounded up to the hour. The entire recorded fault interval is excluded from feature windows, including the rounded start and end. The offline flag represents this exclusion and is not a verified shutdown record. The documented air leak intervals used are shown below.

| Start | End | Split |
| --- | --- | --- |
| 2020-04-18 00:00 | 2020-04-18 23:59 | Train |
| 2020-05-29 23:30 | 2020-05-30 06:00 | Train |
| 2020-06-05 10:00 | 2020-06-07 14:30 | Validation |
| 2020-07-15 14:30 | 2020-07-15 19:00 | Test |

The fixed validation period starts on 2020-06-02 at 00:00 and the test period starts on 2020-06-23 at 00:00. The July alert occurred at 04:00 on July 14. Its lead was 34.5 hours to the reported onset and 35 hours to the rounded label. No model was trained on the July event. Metrics cannot establish generalization to a new machine or to other fault types.
