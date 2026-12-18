# Time-to-Event Analysis Platform

汎用の **Time-to-Event / Survival / Reliability Analysis Workbench** です。

「観測開始から、あるイベントが発生するまでの時間」を共通モデルとして扱い、次のようなデータを同じ操作体系で解析できます。

- サーバー障害までの時間
- 機械・部品の故障までの時間
- SaaS解約までの時間
- 患者の死亡・再発までの時間
- 動物の寿命
- 再購入・離脱・退職など、任意の time-to-event データ

このプロジェクトは、単なる統計計算ライブラリではなく、**CSV取込 → データマッピング → 解析 → モデル診断 → 可視化 → レポート出力 → プロジェクト保存**までをWeb UIで行うことを目的としています。

---

## 主な機能

### Survival analysis

- Kaplan–Meier
- 95% confidence interval
- censor mark
- number at risk table
- log-rank test
- pairwise log-rank
- Holm multiple-testing correction
- Cox proportional hazards
- hazard ratio / 95% CI
- forest plot
- Schoenfeld residual based PH diagnostic
- Weibull AFT
- Time Ratio
- Time-varying Cox
- competing risks
- Aalen–Johansen cumulative incidence

### Model evaluation

- Concordance index / C-index
- IPCW Brier score
- calibration table
- Weibull reliability model
- characteristic life
- Weibull mean / MTBF-style metric
- hazard trend
- baseline distribution comparison by AIC
  - Weibull
  - Exponential
  - Log-normal
  - Log-logistic

### Application / Platform

- React / TypeScript frontend
- FastAPI backend
- PostgreSQL
- JWT authentication
- user-scoped projects
- persisted analysis jobs
- Alembic migrations
- Docker Compose
- pytest
- GitHub Actions
- Terraform
- AWS ECS Fargate / RDS / ALB baseline
- HTML report export
- Print / Save as PDF

---

# 1. Quick Start

## 必要環境

最も簡単なのは Docker Compose を使う方法です。

必要なもの:

- Docker
- Docker Compose

リポジトリをcloneします。

```bash
git clone https://github.com/tetsu-labs/time-to-event-analysis-platform.git
cd time-to-event-analysis-platform
```

起動します。

```bash
docker compose up --build
```

起動後:

| Service | URL |
|---|---|
| Frontend | http://localhost:5173 |
| FastAPI | http://localhost:8000 |
| OpenAPI / Swagger | http://localhost:8000/docs |
| Health check | http://localhost:8000/health |

停止:

```bash
docker compose down
```

DB volumeも削除する場合:

```bash
docker compose down -v
```

---

# 2. 基本的な使い方

基本操作は次の流れです。

```text
CSVを用意
  ↓
CSV upload
  ↓
Time / Event / Group / Covariates を指定
  ↓
Analyze now
  ↓
Kaplan–Meier / Cox / Reliability 等を確認
  ↓
診断結果を確認
  ↓
HTML / PDF report
```

---

# 3. 最小CSV

最も単純な解析には、最低限次の2列が必要です。

```csv
time,event
12,1
18,0
21,1
25,1
31,0
```

意味:

| Column | Meaning |
|---|---|
| `time` | 観測開始からイベントまたは観測終了までの時間 |
| `event` | イベント発生=1、打ち切り=0 |

### event = 0 とは

`0` は「何も起きなかった」という意味ではなく、**観測期間内にはイベントを確認できなかった**ことを表します。

例:

- サーバーが観測終了時点まで故障しなかった
- 契約者が観測終了時点まで解約しなかった
- 患者が追跡終了時点まで生存していた

これを right censoring として扱います。

---

# 4. 2群を比較する

例えば、新旧サーバー構成で障害までの時間を比較する場合:

```csv
time,event,group
120,1,old
180,0,old
95,1,old
260,0,new
220,1,new
310,0,new
```

UIでは:

```text
Time  = time
Event = event
Group = group
```

を選択します。

解析すると主に次が表示されます。

- Kaplan–Meier curve
- 95% CI
- censor marks
- number at risk
- median event time
- log-rank p-value

### log-rank p-value

2群のsurvival curve全体に差があるかを検定します。

一般的な目安:

```text
p < 0.05
→ 統計的な差を示す証拠がある

p >= 0.05
→ 有意差を確認できない
```

ただし、**p-valueだけで実務判断を行わない**でください。

曲線、効果量、信頼区間、サンプルサイズも同時に確認してください。

---

# 5. 3群以上を比較する

例:

```csv
time,event,region
105,1,ap-northeast-1
180,0,ap-northeast-1
130,1,us-east-1
210,1,us-east-1
240,0,eu-west-1
300,1,eu-west-1
```

`Group = region` とします。

本アプリは各組み合わせについて pairwise log-rank を実行し、さらに **Holm correction** を行います。

表示例:

| A | B | raw p | Holm p |
|---|---|---:|---:|
| Tokyo | Virginia | 0.012 | 0.024 |
| Tokyo | Ireland | 0.041 | 0.041 |
| Virginia | Ireland | 0.300 | 0.300 |

多群比較では、通常は **raw p ではなく補正後の Holm p** を優先して確認します。

---

# 6. Cox proportional hazards

イベント発生までの時間に複数の要因が影響しているかを調べる場合に使います。

例:

```csv
time,event,cpu_p95,memory_p95,change_count
120,1,92,84,5
180,0,65,60,1
95,1,96,88,8
260,0,55,49,0
220,1,82,75,4
310,0,48,52,1
```

UIで:

```text
Time       = time
Event      = event
Covariates = cpu_p95
             memory_p95
             change_count
```

を選択します。

出力:

- Hazard Ratio
- 95% CI
- p-value
- Forest plot
- PH assumption diagnostic
- C-index
- IPCW Brier score
- calibration

---

# 7. Hazard Ratio の読み方

例:

```text
cpu_p95 HR = 1.30
```

他の変数が一定というモデル上の条件で、説明変数が1単位増加したときのhazard変化を表します。

一般的には:

```text
HR > 1
→ event hazard が高くなる方向

HR = 1
→ ほぼ変化なし

HR < 1
→ event hazard が低くなる方向
```

ただし、変数の単位に注意してください。

例えばCPUを0〜100の数値で入れる場合、

```text
HR = 1.03
```

は「CPU利用率が1ポイント増えるごと」の効果です。

10ポイント単位で解釈したい場合は、入力変数自体を

```text
cpu_p95_10 = cpu_p95 / 10
```

のようにスケーリングすると解釈しやすくなります。

---

# 8. PH assumption

通常のCox modelは **比例ハザード仮定** を置きます。

本アプリではSchoenfeld residualベースの診断を行います。

表示:

```text
PASS
REVIEW
```

目安:

```text
p >= 0.05
→ PH violation の強い証拠なし

p < 0.05
→ PH assumption を再検討
```

PH assumptionに問題がある場合は、次を検討してください。

- Time-varying Cox
- stratification
- time interaction
- AFT model

本アプリではWeibull AFTも同時に利用できます。

---

# 9. Weibull AFT

AFT = Accelerated Failure Time model です。

Coxがhazard ratio中心なのに対し、AFTでは**イベントまでの時間そのものがどの程度伸びる/短くなるか**をTime Ratioとして解釈できます。

例:

```text
Time Ratio = 1.20
```

モデル上ではイベントまでの時間が約1.2倍になる方向です。

```text
Time Ratio > 1
→ eventまでの時間が長くなる方向

Time Ratio < 1
→ eventまでの時間が短くなる方向
```

---

# 10. Weibull Reliability

機械故障やサーバー障害ではWeibull分布が有用です。

表示される主な指標:

- Shape `rho`
- Characteristic Life `lambda`
- MTBF / mean
- hazard trend

### Shape rho

```text
rho < 1
→ decreasing hazard
   初期故障型

rho ≈ 1
→ approximately constant hazard
   ランダム故障型に近い

rho > 1
→ increasing hazard
   摩耗・劣化型
```

### Characteristic Life

Weibull分布の `lambda` です。

約63.2%がeventを経験する時点に対応します。

### MTBF / mean

Weibull分布から推定した平均event timeです。

本アプリでは便宜上SRE画面でもMTBF-style metricとして表示しますが、データ定義に応じて「平均故障時間」「平均イベント時間」など適切な名称で解釈してください。

---

# 11. モデル比較

本アプリは次のbaseline distributionを同じデータにfitします。

- Weibull
- Exponential
- Log-normal
- Log-logistic

比較にはAICを使います。

表示:

```text
AIC
Delta AIC
BEST
```

原則:

```text
AIC が小さい
→ 相対的に良いfit

Delta AIC = 0
→ 今回の候補中でbest
```

AICが最小だからといって、そのモデルが絶対的に正しいという意味ではありません。

モデル仮定と用途も確認してください。

---

# 12. Model performance

Cox modelを作成した場合は予測性能も表示します。

## C-index

イベント順序をどれだけ正しくrankingできるかを見る指標です。

大まかな目安:

```text
0.5
→ ランダムに近い

0.6〜0.7
→ 限定的〜中程度

0.7〜0.8
→ 比較的良好

0.8+
→ 強い識別性能
```

これは絶対的な合否基準ではありません。

データ数、domain、external validationの有無も重要です。

## IPCW Brier score

指定時点での予測誤差です。

打ち切りをIPCWで補正しています。

```text
小さいほど良い
```

C-indexがranking性能を評価するのに対し、Brier scoreは予測確率そのものの誤差を評価します。

## Calibration

予測riskと実際に観測されたriskを比較します。

理想:

```text
Predicted risk ≈ Observed risk
```

差が大きい場合、rankingは良くても確率予測としては不正確な可能性があります。

---

# 13. Time-varying Cox

CPU、メモリ、リクエスト数などが時間とともに変化する場合、通常の1行1対象のCoxでは情報を正しく表現できません。

その場合はstart-stop形式を使用できます。

例:

```csv
server_id,start,stop,event,cpu_p95
srv01,0,24,0,42
srv01,24,48,0,71
srv01,48,72,1,94
srv02,0,24,0,38
srv02,24,48,0,51
srv02,48,72,0,62
```

UIで:

```text
Subject / ID = server_id
Start        = start
Stop         = stop
Event        = event
Covariates   = cpu_p95
```

を指定します。

条件:

```text
stop > start
```

である必要があります。

同一subjectについて複数行を持たせることで、時間変化するcovariateを解析できます。

---

# 14. Competing Risks

event原因が複数存在する場合に使用します。

例:

```csv
time,event
100,1
120,2
180,0
210,1
230,3
260,0
```

event coding:

```text
0 = censored
1 = cause 1
2 = cause 2
3 = cause 3
...
```

複数の正のevent codeを検出すると、自動的にAalen–Johansenでcauseごとのcumulative incidenceを推定します。

例:

サーバーなら:

```text
0 = 観測終了まで障害なし
1 = hardware failure
2 = application failure
3 = network failure
```

単純なKaplan–Meierを各causeの発生確率として読むのではなく、competing riskのcumulative incidenceを確認してください。

---

# 15. SRE / Server Reliability で使う

Domainで `server` を選択すると、SRE用途を意識したReliability Dashboardが表示されます。

推奨CSV:

```csv
time_to_incident,event,region,instance_type,deploy_version,cpu_p95,memory_p95,requests_per_sec,change_count
72,1,ap-northeast-1,c6i.large,v1.4.2,91,82,1200,6
168,0,ap-northeast-1,c6i.large,v1.4.2,64,59,850,1
48,1,us-east-1,m6i.large,v1.4.1,96,88,1450,9
240,0,us-east-1,m6i.large,v1.4.3,53,51,720,0
```

おすすめmapping:

```text
Time  = time_to_incident
Event = event

Group候補:
- region
- instance_type
- deploy_version

Covariates候補:
- cpu_p95
- memory_p95
- requests_per_sec
- change_count
```

これにより、例えば次を調べられます。

### deploy version比較

```text
Group = deploy_version
```

→ versionごとのtime-to-incident curveを比較。

### region比較

```text
Group = region
```

→ region間の障害発生時間差を比較。

### resource load

```text
Covariates:
cpu_p95
memory_p95
requests_per_sec
```

→ resource loadとincident hazardの関連をCoxで分析。

### change risk

```text
Covariate = change_count
```

→ 変更回数と障害hazardの関連を検討。

注意:

この解析は**因果関係を自動的に証明するものではありません**。

例えば、

```text
CPU高負荷 ↔ 障害
```

という関連があっても、

```text
CPU高負荷 → 障害
```

という因果が確定したわけではありません。

---

# 16. SaaS Churn で使う

例:

```csv
days,event,plan,monthly_usage,support_tickets
120,1,basic,12,4
300,0,pro,45,1
90,1,basic,8,5
410,0,enterprise,80,0
```

定義:

```text
Time  = 契約継続日数
Event = 解約なら1
Group = plan
```

分析例:

- plan別churn curve
- usageとchurn hazard
- support ticket数とchurn hazard

---

# 17. Machine Reliability で使う

例:

```csv
hours,event,model,temperature,load
1200,1,A,82,0.91
1800,0,A,70,0.65
900,1,B,91,0.95
2400,0,B,68,0.58
```

定義:

```text
Time  = 稼働時間
Event = 故障
Group = model
```

特に確認するもの:

- KM curve
- Weibull rho
- characteristic life
- MTBF-style mean
- baseline distribution AIC

---

# 18. Clinical / Biology Data

医学・生物学データにも利用できます。

ただし、このアプリは現時点で**研究補助・解析学習用**です。

医療機器・臨床判断システムとしての認証や検証を受けたものではありません。

医療判断には使用しないでください。

---

# 19. Project保存

ログインするとprojectを保存できます。

流れ:

```text
Register / Login
↓
Project name
↓
Save project
```

保存対象には、解析データとmapping/configurationを含められます。

複数解析を管理したい場合に使用します。

---

# 20. Analysis Jobs

ログイン後は解析をjobとして登録できます。

```text
Queue analysis job
```

job statusを一覧で確認できます。

現在のbackground job機構はFastAPIのBackgroundTasksベースです。

そのため、本格的な分散処理や耐障害queueとしては未完成です。

将来的には:

- SQS
- worker
- retry
- dead-letter queue

などへ拡張可能です。

---

# 21. レポート出力

解析後:

```text
Download HTML report
```

でself-contained HTML reportを保存できます。

また:

```text
Print / Save PDF
```

からブラウザの印刷機能を利用してPDF化できます。

レポートには主に:

- N / Events / Censored
- KM summary
- pairwise log-rank
- Cox HR
- model performance
- Weibull reliability
- model comparison
- analysis guidance

が含まれます。

---

# 22. Analysis Guide

画面下部に解析結果に応じたルールベースのguideが表示されます。

例:

```text
PH assumption violation
→ time-varying model / AFTを検討

multiple event causes
→ competing risksを優先

low C-index
→ individual prediction modelとして過信しない
```

重要:

**LLMが統計値を計算しているわけではありません。**

数値計算は:

- lifelines
- pandas
- numpy
- scipy

で実行します。

Guideは結果をもとにしたルールベースの補助説明です。

---

# 23. よくあるエラー

## Analyze now が押せない

最低限:

```text
2 rows以上
Time column
Event column
```

が必要です。

---

## Coxが表示されない

次を確認してください。

- covariateを選択したか
- covariateが数値か
- 欠損値が多すぎないか
- sample sizeが小さすぎないか
- covariateにvariationがあるか

---

## Time-varying Coxが表示されない

必要:

```text
ID
Start
Stop
Event
Covariate
```

さらに:

```text
Stop > Start
```

である必要があります。

---

## Cox convergence error

代表的原因:

- 完全分離
- 極端に小さいsample size
- 共線性
- variationのない変数
- event数に対してcovariateが多すぎる

covariate数を減らすかデータを確認してください。

---

## event列が0/1以外

複数の正の整数:

```text
0, 1, 2, 3...
```

はcompeting risksとして解釈します。

単一eventのsurvival analysisなら:

```text
0 / 1
```

にしてください。

---

# 24. APIから直接使う

Swagger UI:

```text
http://localhost:8000/docs
```

代表endpoint:

```text
POST /api/analyze
```

例:

```json
{
  "records": [
    {"time": 5, "event": 1, "group": "A"},
    {"time": 8, "event": 0, "group": "A"},
    {"time": 4, "event": 1, "group": "B"},
    {"time": 9, "event": 1, "group": "B"}
  ],
  "time_col": "time",
  "event_col": "event",
  "group_col": "group",
  "covariates": [],
  "seed": 12345
}
```

Time-varying Coxを利用する場合:

```json
{
  "records": [
    {"id": 1, "start": 0, "stop": 5, "event": 0, "load": 0.5, "time": 5},
    {"id": 1, "start": 5, "stop": 10, "event": 1, "load": 0.9, "time": 10}
  ],
  "time_col": "time",
  "event_col": "event",
  "covariates": ["load"],
  "id_col": "id",
  "start_col": "start",
  "stop_col": "stop"
}
```

---

# 25. Architecture

```text
Browser
  │
  ▼
React / TypeScript / Vite
  │ REST
  ▼
FastAPI
  │
  ├── lifelines
  ├── pandas
  ├── numpy
  └── scipy
  │
  ▼
PostgreSQL

Development / Delivery
  ├── Docker Compose
  ├── pytest
  ├── GitHub Actions
  ├── Alembic
  └── Terraform

AWS baseline
  Internet
     │
     ▼
    ALB
     │
     ▼
 ECS Fargate
     │
     ▼
 RDS PostgreSQL
```

---

# 26. Database Migration

Alembicを使用します。

```bash
cd backend
alembic upgrade head
```

migration rollback:

```bash
alembic downgrade -1
```

CIではmigrationのupgrade / downgradeも検証します。

---

# 27. Tests

Backend:

```bash
cd backend
pytest -q
```

Frontend:

```bash
cd frontend
npm install
npm run build
```

Docker integration:

```bash
docker compose up -d --build
curl http://localhost:8000/health
```

GitHub Actions:

https://github.com/tetsu-labs/time-to-event-analysis-platform/actions

---

# 28. Public Dataset Validation

公開NCCTG lung cancer survival dataを使い、R `survival` とPython側の結果をクロスチェックしています。

検証対象:

- N
- event count
- Kaplan–Meier median
- log-rank p-value
- Cox hazard ratio

目的は、「自分のコードが自分のテストに通った」だけでなく、**独立した成熟実装との数値一致を確認すること**です。

---

# 29. AWS / Terraform

Terraform baselineには次を含みます。

- VPC
- subnets
- Security Groups
- ALB
- ECS Fargate
- RDS PostgreSQL
- ECR

AWS deployment workflowはGitHub OIDCを前提としています。

必要なGitHub Actions secrets:

```text
AWS_ROLE_ARN
TTE_DB_PASSWORD
TTE_JWT_SECRET
```

現時点ではAWS認証情報が未設定のため、**実AWS deploymentは未完了**です。

Terraform codeおよびCI validationと、実AWS稼働実績は区別してください。

---

# 30. 注意事項

このアプリは統計解析の自動化・研究補助・信頼性分析・教育目的のプラットフォームです。

次のことを自動的に保証するものではありません。

- 因果関係
- 正しい研究デザイン
- 十分なsample size
- missing dataの妥当な処理
- model assumptionの成立
- clinical validity
- production SRE decisionの妥当性

結果はdomain knowledgeと合わせて解釈してください。

---

# 31. Portfolio Perspective

このprojectでは、単一ドメイン向けの寿命解析prototypeから、問題構造を抽象化し、汎用Time-to-Event platformへ再設計しています。

主な技術要素:

```text
React
TypeScript
FastAPI
Python
PostgreSQL
SQLAlchemy
JWT
Alembic
Docker
GitHub Actions
Terraform
AWS
Survival Analysis
Reliability Engineering
CI / Testing
```

特に、**アプリ実装だけではなく、統計検証・CI・DB migration・containerization・IaCまで一体化していること**をportfolio上の主な価値としています。

---

## Repository

https://github.com/tetsu-labs/time-to-event-analysis-platform
