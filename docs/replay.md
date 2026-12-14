# TeslaRadar 시세 재생 실험

일일 보고서를 만드는 `radar`와 별개로 동작한다. 입력은 단일 종목의 시계열이다. 시세를 파일에 기록하는 단계와 완료된 파일을 이용한 모의 체결 단계를 분리했다. 계좌나 증권사 인증 정보, 주문 전송 경로가 없다.

## 가장 짧은 실행 경로

저장소 루트에서 Python 3.12를 사용한다. 데모와 CSV 재생에는 표준 라이브러리만 필요하다. 파일을 쓸 때 새 이름을 사용한다. 아래 명령은 같은 파일을 덮어쓰지 않는다.

```sh
python -m replay run --demo 5000 --export synthetic.csv
python -m replay run --csv synthetic.csv --lookback 3 --units 5 --fee-bps 1 --slip-bps 2
python -m unittest discover -s tests -p test_replay.py -v
```

시드 91의 가상 입력 5,000건을 기본값으로 재생하면 모의 체결 1,807건, 기말 5주, 수수료 12,885센트, 평가손익 -54,237센트, 최대 낙폭 54,352센트다. 이 수치는 재현성 검사용이다. 입력 SHA-256과 규칙을 출력하므로 같은 시세를 비교할 수 있다. 출처 종류가 다르면 실행 ID도 달라진다.

![가상 데이터로 확인한 Qt 화면](replay.png)

## 데이터 규격과 계산 순서

| CSV 열 | 단위 및 검사 |
| --- | --- |
| seq | 1부터 시작하는 연속 정수다. 누락·중복·역순은 거부한다. |
| time_ms | UTC 유닉스 밀리초다. 이전 값보다 반드시 커야 한다. |
| bid, ask | 센트 단위 정수다. 0보다 크고 bid ≤ ask여야 한다. |
| bid_size, ask_size | 해당 호가의 잔량이다. 0이면 그 방향으로 체결되지 않는다. |

```csv
seq,time_ms,bid,ask,bid_size,ask_size
1,1735891200100,19999,20001,3,5
2,1735891200200,20004,20006,2,1
```

1. 직전 호가까지 정한 목표 보유량과 현재 수량의 차이만 이번 호가에서 처리한다. 첫 표본으로 바로 체결할 수 없다.
2. 증가분은 매도호가, 감소분은 매수호가를 사용하고 각각 불리한 방향으로 슬리피지를 적용한다. 각 잔량과 현금 한도를 적용하며 신용·공매도는 허용하지 않는다. 미체결 잔량은 다음 목표량과 현재 보유량을 기준으로 다시 계산한다.
3. 가격에 적용할 슬리피지와 체결 대금에 부과할 수수료를 각각 1센트 단위로 올림한다. 1bp는 0.01%다. 현재 현금과 보유 수량을 갱신하고 마지막 매수호가로 평가한다. 마지막 표본에서 강제 청산하지 않는다. 최대 낙폭은 시작 자금부터 누적 평가액의 고점과 이후 평가액 간 최대 차액이다.
4. 현재 중간값이 N개 호가 전보다 클 때 목표량을 지정 수량으로, 그 외에는 0으로 둔다. 기본 N은 3, 수량은 5, 시작 현금은 1,000,000센트다. 미래 호가를 참조하지 않는다.

시간 간격이 불규칙해도 N은 표본 수다. 동일 시각에 여러 건이 들어오는 원시 거래소 데이터, 호가 대기열 순위, 시장충격, 배당 현금흐름, 세금 및 거래소별 규칙은 다루지 않는다. 입력과 체결 목록은 메모리에 보관하므로 짧은 기간별 실험에 적합하다.

## TSLA 가격 입력

```sh
python -m pip install -r requirements.txt
python -m replay run --history 2025-01-02 2025-02-01 --export daily.csv
python -m replay capture captured.csv --seconds 120 --limit 20
python -m replay run --csv captured.csv
```

- `--history`는 yfinance의 조정 종가를 조회한다. 시작일을 포함하고 종료일을 제외한다. 시간 필드는 공급자가 부여한 일봉 날짜다. 실제 장중 체결 시각으로 해석하지 않는다. 일일 보고서의 조정 전 종가와 값이 다를 수 있다.
- `capture`는 비동기 WebSocket으로 TSLA의 최근 가격만 기록한다. 같은 시각과 과거 시각을 건너뛴다. 수신량이 부족하거나 휴장 중이면 제한시간 후 종료 코드 2를 반환할 수 있다. 남은 파일의 행 수를 먼저 확인한다. 시간 제한 전에 연결이 실패하면 파일이 없을 수도 있다.
- 두 경로 모두 가격에서 1센트를 빼고 더해 양쪽 호가를 만들며 잔량은 각각 1주로 가정한다. 실제 최우선 호가와 실체결 이력을 재현하지 않는다. 직접 제공한 CSV의 원천과 호가 가정은 별도로 보관한다.

## 선택 기능

```sh
python -m pip install -r replay/requirements.txt
python -m replay run --demo 5000 --archive demo.h5
python -m replay verify demo.h5
python -m replay.viewer demo.h5
```

HDF5에는 원본 호가, 모의 체결, 규칙, 입력 해시, 요약이 저장된다. 검증과 Qt 열기는 모의 체결을 다시 계산해 저장값과 대조한다. 이는 내부 일관성 검사다. 신뢰하는 로컬 파일만 연다. Qt 화면은 손익 경로와 최근 500건까지 표시한다.

MongoDB가 필요하면 실행 환경의 `TESLARADAR_MONGO_URI`에 사용 권한이 있는 테스트 DB 연결 주소를 지정하고 `python -m replay run --demo 5000 --mongo`를 실행한다. `teslaradar.replays`에 요약만 저장한다. 같은 출처·입력·규칙의 실행은 같은 키로 갱신한다. 주소나 비밀번호는 Git에 넣지 않는다.

## C++ 처리와 지연시간

```sh
g++ -std=c++17 -Wall -Wextra -O3 native/quotes.cpp -o quote-worker
python -m replay.benchmark ./quote-worker --count 6400 --batch 1 32
```

Windows에서는 실행 파일명에 `.exe`를 붙인다. Linux 컨테이너로도 같은 작업을 재현할 수 있다.

```sh
docker build -f native/bench.Dockerfile -t teslaradar-quote-bench:local .
docker run --rm --network none --read-only teslaradar-quote-bench:local
```

Python과 C++ 사이에서 표준 입출력 파이프로 호가를 보낸다. C++은 중간가격의 두 배, 잔량 차이, 최근 32개 호가의 최대 스프레드를 계산한다. 템플릿과 단조 덱으로 최대값을 갱신한다. Python에서 같은 구간을 직접 순회한 결과와 모든 행을 비교한다. 불일치가 한 건이라도 있으면 측정을 실패 처리한다.

### 2026-12-15 로컬 실행 예시

| 환경 | 묶음 크기 | 측정 묶음 수 | 왕복 p50 (µs) | 왕복 p95 (µs) | 왕복 p99 (µs) | 건당 평균 (µs) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Windows AMD64 · Zig C++ -O2 | 1 | 6,400 | 48.100 | 84.200 | 109.700 | 52.353 |
| Windows AMD64 · Zig C++ -O2 | 32 | 200 | 485.800 | 615.000 | 639.900 | 15.456 |
| Linux x86_64 · Docker g++ -O3 | 1 | 6,400 | 93.501 | 153.803 | 211.404 | 101.405 |
| Linux x86_64 · Docker g++ -O3 | 32 | 200 | 160.103 | 332.007 | 568.012 | 5.785 |

각 조건에서 준비 구간 20묶음을 제외하고 요청 쓰기부터 응답 한 줄 수신까지 측정했다. 백분위는 가까운 상위 순위로 집계한다. 건당 평균은 측정한 왕복 시간 총합을 호가 수로 나눈 값이다. 묶음 생성 대기, Python의 직렬화와 결과 대조 시간은 제외했다. 32건씩 묶으면 건당 처리 비용은 감소했지만 묶음 응답은 더 늦었다. 컴파일러와 호스트 상태가 달라 운영체제 간 순위를 매길 수 없다. 실거래망이나 DMA 지연시간 측정값으로 사용할 수 없다.

## 검증과 협업

```sh
python -m pip install -r requirements.txt -r replay/requirements.txt "mongomock>=4.3,<5"
python -m radar.eval
python -m radar.quality
python -m unittest discover -s tests -v
```

헤드리스 환경에서는 `QT_QPA_PLATFORM=offscreen`을 설정한다. `RADAR_WORKER`에 빌드한 실행 파일 경로를 지정하면 C++ 대조 테스트가 포함된다. 선택 의존성이 없을 때는 해당 테스트가 생략된다. GitHub Actions는 실제 거래망에 접속하지 않고 임시 MongoDB에서 동일 실행의 중복 저장도 검사한다.

[정합성 회귀 테스트](../tests/test_consensus.py)는 12월 4일과 5일의 저장된 연구 자료로 보고서를 다시 구성한다. 발표 전 비교표가 있을 때와 없을 때를 구분한다. [공시 시점 테스트](../tests/test_events.py)는 정규 마감과 같은 시각을 장중으로 분류하는 기존 규칙, 주말, 미완료 거래일과 발표 당일 예상치 제외를 확인한다.
