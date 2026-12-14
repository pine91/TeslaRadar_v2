# TeslaRadar

테슬라(TSLA)의 정규장 등락을 나스닥 종합지수와 S&P 500에 비교하고, 최근 24시간에 발표된 세계 경제 뉴스와 미국·EU·중국 정부 경제정책을 분석합니다. 한국어 Markdown을 reports/YYYY-MM-DD.md에 저장합니다. 모든 날짜는 보고서에는 한국시간, 시세에는 미국 동부 거래일을 사용합니다.

## 모의 체결과 백테스트

일일 보고서와 분리된 [시세 재생 실험](docs/replay.md)에서 과거 데이터와 가상 호가를 검증할 수 있습니다. Python 3.12로 아래 명령을 실행하면 외부 연결 없이 가상 호가 5,000건의 수수료, 평가손익, 최대 낙폭을 계산합니다.

```sh
python -m replay run --demo 5000
```

실제 주문은 전송하지 않습니다. [재현 방법과 C++ 지연시간 측정](docs/replay.md)에서 CSV 입력, 일별 조정 종가, 읽기 전용 스트리밍, HDF5 재검증과 MongoDB 저장 방법을 확인할 수 있습니다.

![Qt로 확인한 가상 호가 5,000건의 누적 평가손익과 모의 체결 내역](docs/replay.png)

## 로컬 실행

Docker Desktop을 실행하고 PowerShell에서 아래 명령을 실행합니다. 초기 실행 시 Docker 이미지와 Qwen 가중치를 내려받습니다. 보고서 쓰기는 API가 실행되고 인증이 완료된 후 시작됩니다.

```powershell
if (-not (Test-Path .env)) {
    $token = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))
    Set-Content -LiteralPath .env -Encoding ascii -Value "RADAR_TOKEN=$token"
}
docker compose up -d --build
.\run-local.ps1
```

- API 상태는 `http://127.0.0.1:8180/health`에서 확인합니다. `POST /run`은 `Authorization: Bearer <RADAR_TOKEN>`이 필요합니다.
- 같은 날짜에 재실행하면 그 날짜 보고서를 갱신합니다. 보고서 날짜와 검증 상태를 확인하세요.
- 가드레일과 시세 계산 점검은 `docker compose exec radar python -m radar.eval`로 실행합니다.
- [기존 수동 분석 절차](agent.md)를 참고할 수 있습니다. 예약 실행 시간은 한국시간 매일 오전 8시입니다.

## 사진에 나온 기술 적용

| 기술 | 사용 위치 |
| --- | --- |
| LangChain, LangGraph, 멀티 에이전트 | 정책·거시와 기업 요인을 병렬 분석하고 별도 모델 호출에서 종합합니다. 모델 프롬프트와 검증 규칙은 radar/workflow.py에 있습니다. |
| Tool Calling, MCP, 외부 API | LangGraph ToolNode가 stdio MCP를 통해 Yahoo Finance 정규장 시세와 뉴스·기관 RSS를 가져옵니다. |
| RAG, Vector DB, 검색 | Ollama의 Qwen3 임베딩과 Qdrant 코사인 검색을 사용합니다. 최근 뉴스와 공식 정책 자료를 별도로 검색하고 출처를 붙입니다. |
| Ollama, vLLM | 로컬은 Ollama를 사용합니다. GPU 배포에서는 vLLM이 채팅 모델을, Ollama가 임베딩을 제공합니다. |
| Docker, Kubernetes | compose.yaml은 로컬 서비스, deploy/kubernetes.yaml은 GPU 노드의 서비스와 매일 아침 CronJob을 구성합니다. |
| Dify | deploy/dify-workflow.yaml을 Studio에서 DSL 가져오기로 열어 에이전트 API를 실행하고 보고서를 반환합니다. |
| 평가, 가드레일, 프롬프트 엔지니어링 | 인용 ID, 외부 링크, 매매 권유 패턴, 상대수익률을 검사합니다. 자료 수집 실패를 표시하고 출력에 문제가 있으면 한 번 재생성합니다. |
| LoRA 파인튜닝 | training/finetune.py가 사용자가 준비한 학습 데이터로 Qwen 어댑터를 학습합니다. |

기사 제목은 보도 단서로 사용합니다. 정규장이 휴장하면 최근 거래일을 표시하고, 공급자에서 해당 거래일 시세를 받지 못하면 해당 항목을 비웁니다. 인용 형식 검사는 인용된 기사에서 주장을 실제로 확인하는 절차를 대체할 수 없습니다.

## Dify 연동

[DSL](deploy/dify-workflow.yaml)을 가져온 뒤 `RADAR_URL`을 **Dify 백엔드가 접근할 수 있는** 주소로 바꾸고, `RADAR_TOKEN`에 .env와 같은 값을 Secret으로 설정합니다. 같은 Kubernetes 네임스페이스라면 `http://radarsvc:8180`을 사용합니다. 로컬 Compose에서는 기본 API가 Windows 루프백에만 공개됩니다. 로컬 Dify가 다른 Docker 네트워크에 있으면 두 서비스를 공유 네트워크에 연결해 컨테이너 서비스 이름으로 호출하세요. Dify HTTP 노드의 읽기 제한 시간은 로컬 모델 실행 시간에 맞춰 설정합니다.

## vLLM 및 클라우드·온프레미스 GPU

CUDA 환경과 지원되는 GPU에서 `CHAT_URL=http://vllm:8000/v1`, `CHAT_MODEL=Qwen/Qwen3-1.7B`를 .env에 추가하고 `docker compose --profile gpu up -d --build`로 실행합니다. Kubernetes에서는 NVIDIA 디바이스 플러그인, 동적 스토리지, Kubernetes 1.27 이상을 준비합니다. radar 이미지를 빌드해 대상 레지스트리에 올린 후 deploy/kubernetes.yaml의 이미지를 교체합니다. 동일 네임스페이스에 `RADAR_TOKEN` 키가 있는 `radar-secret`을 생성한 후 `kubectl apply -f deploy/kubernetes.yaml`을 실행합니다. CronJob과 Codex 예약을 같은 보고서 경로에 동시에 연결하지 않습니다.

## 파인튜닝

GPU 훈련 환경에 training/requirements.txt를 설치합니다. 각 행이 `{"messages":[{"role":"user","content":"..."},{"role":"assistant","content":"..."}]}` 형식인 검수된 JSONL을 준비한 뒤 `python training/finetune.py path/to/data.jsonl`로 실행합니다. 기본 어댑터 경로는 adapters/teslaradar입니다. 별도 평가 데이터로 확인한 후 vLLM에 `--enable-lora --lora-modules teslaradar=/path/to/adapter`를 추가하고 `CHAT_MODEL=teslaradar`를 설정해 사용합니다.

## SEC 공식 재무자료

보고서는 SEC EDGAR Submissions와 XBRL Company Facts에서 Tesla(CIK 1318605)의 최신 정기공시를 확인합니다. 분기 손익, 누적 현금흐름, 기말 현금을 전년 같은 기간과 비교하고 공시 원문을 연결합니다. 당해 회계기간의 정기공시가 없으면 최근 제출분의 실제 회계연도를 표시합니다. 공시 시점과 뉴스 관측 구간은 별도로 표시하며, 모델 출력 검증에 실패해도 SEC 표를 보존합니다. 직접 실행 시 환경변수 SEC_USER_AGENT로 EDGAR 요청의 조직·연락처 식별 정보를 설정할 수 있습니다.

## 펀드매니저 관점

일일 보고서는 SEC 공시의 매출과 영업이익률을 기준으로 하방·공시 기준·상방 시나리오를 계산합니다. 기본 가정은 매출 ±5%, 마진 ±1%p이며 미래 실적 예측과 구분합니다. 컨센서스, 내재가치, 펀드 비중에 필요한 데이터와 확인할 질문을 함께 표시합니다.

매일 영어 분석 원문은 reports/YYYY-MM-DD.en.md에, 한국어 보고서는 reports/YYYY-MM-DD.md에 저장합니다. 한국어 보고서의 AI 분석 본문은 검증된 영문을 번역합니다. 영어 파일에는 조회한 자료의 제목과 출처 링크를 남기며 기사 전문은 내려받지 않습니다.

## 투자 가설 추적

한국어 보고서 상단에 공시 전 시장 기대와 실제, 정책 원문, 사업별 민감도, SEC 접수 전후 시장을 표시합니다. 재현에 필요한 계산 입력과 출처는 reports/YYYY-MM-DD.research.json에 보존합니다. 이전 날짜 기록과 비교해 가정·기준 분기 변경을 표시합니다.

radar/research_inputs.json은 출처가 검증된 분기별 테슬라 IR 컨센서스와 사업별 분기 표, 관세 주석을 보관합니다. 현재 2026년 3분기를 포함하며 다른 분기는 확인된 원문을 추가할 때만 비교합니다. 공시 시각은 SEC EDGAR에서 자동 수집하며, 8-K와 분기의 연결이 검증된 경우에는 그 시각을 사용하고 그 외에는 최신 10-Q/10-K 접수 시각을 사용합니다. 일간 종가 창과 상대수익률은 발표의 인과 효과를 추정하지 않습니다.

## 리서치 웹 화면

React와 TypeScript로 저장된 한국어 보고서를 표시합니다. 날짜를 선택해 정규장 요약, 투자 가설, 정책과 뉴스, 출처를 확인할 수 있습니다.

```powershell
cd web
pnpm install --frozen-lockfile
pnpm dev
```

브라우저에서 http://127.0.0.1:5173 을 엽니다. 정적 배포 파일은 `pnpm build`로 `web/dist/`에 생성되며 빌드 시점의 보고서를 포함합니다.
모바일 전용 화면은 같은 서버의 http://127.0.0.1:5173/mobile/ 에서 열 수 있습니다.
