# 💪 B-Move AI 블로그 스튜디오

팀이 같이 쓰는 네이버 블로그 자동화 앱입니다.

**키워드 추천 → 경쟁 글 분석 → AI 글쓰기 → 이미지 자동 생성 → 네이버 업로드**

| 단계 | 하는 일 | 사용하는 API |
|---|---|---|
| 1. 키워드 추천 | 연관 키워드, 월간 검색량, 블로그 문서 수, 포화도로 '황금 키워드' 등급 | 네이버 검색광고 API, 네이버 검색 API |
| 2. 경쟁 글 분석 | 상위 노출 글의 글자수, 사진 수, 소제목, 키워드 반복, 태그 분석과 AI 기획 제안 | 네이버 검색 API, Gemini |
| 3. AI 글쓰기 | 분석 결과와 브랜드 소개를 반영해 소제목·본문·해시태그 작성 | Gemini |
| 4. 이미지 | 대표 이미지와 섹션별 이미지 자동 생성, 내 사진으로 교체 | Gemini 이미지 모델 |
| 5. 업로드 | 서식 복사/HTML/ZIP 제공, 내 PC에서 반자동 업로드(임시저장) | 내 PC의 Playwright |

## 여러 명이 쓰는 방식
- 처음 접속하면 **관리자 계정**을 만듭니다.
- 관리자가 **관리자 → 팀원 관리**에서 팀원 계정을 추가합니다.
- API 키는 관리자만 한 번 등록하면 팀 전체가 같이 씁니다. 팀원은 키를 몰라도 됩니다.
- 글은 팀 전체가 보고 고칠 수 있습니다. 삭제는 작성자와 관리자만 할 수 있습니다.
- **관리자 → 사용량**에서 사람별 글 생성 수와 이미지 생성 수(=AI 비용)를 봅니다.

## 실행
```bash
pip install -r requirements.txt
streamlit run app.py
```

API 키는 관리자 화면에서 넣거나, `.streamlit/secrets.toml.example`을 `secrets.toml`로 복사해 넣습니다.

- Gemini: https://aistudio.google.com/apikey
- 네이버 검색 API: https://developers.naver.com/apps (애플리케이션 등록 → '검색')
- 네이버 검색광고 API: https://searchad.naver.com (도구 → API 사용 관리)

검색광고 키가 없으면 키워드 단계는 AI 추천만 제공합니다(실제 검색량 없음).

## 네이버 업로드
네이버 블로그는 글쓰기 공식 API가 종료되어 두 가지 방식을 제공합니다.

1. **복사해서 붙여넣기 (권장)**: '4. 이미지 · 업로드 → 업로드'에서 서식 포함 복사 후 네이버 에디터에 붙여넣고, 사진은 ZIP에서 끌어다 놓습니다.
2. **반자동 업로드 (실험 기능)**: 내 PC에서 실행합니다.
   ```bash
   pip install -r tools/requirements-uploader.txt
   playwright install chromium
   python tools/naver_upload.py post_12.zip --blog-id 내블로그아이디
   ```
   처음 한 번은 열린 브라우저에서 직접 로그인합니다(비밀번호를 저장하지 않음). 제목·본문·사진을 넣고 **임시저장**까지만 하니, 확인 후 직접 발행하세요.
   네이버 에디터 화면이 바뀌면 `tools/naver_upload.py`의 `SELECTORS`를 고쳐야 할 수 있습니다.
   짧은 시간에 많은 글을 자동으로 올리면 계정이 제한될 수 있으니 한 편씩 확인하며 올리세요.

## 사무실 PC에 설치하기 (Windows)
1. [python.org](https://www.python.org/downloads/)에서 Python 3.11 이상 설치 (설치 화면에서 **Add python.exe to PATH** 체크)
2. GitHub에서 **Code → Download ZIP**으로 받아 원하는 곳(예: `C:\bmove`)에 압축 해제
3. `install.bat` 더블클릭 → 설치
4. `start.bat` 더블클릭 → 앱 실행. 창에 팀원 접속 주소(`http://192.168.x.x:8501`)가 나옵니다
5. 팀원이 접속이 안 되면 `open-firewall.bat`을 **마우스 오른쪽 → 관리자 권한으로 실행**
6. PC를 켤 때 자동 실행: `Win + R` → `shell:startup` 입력 → 열린 폴더에 `start.bat`의 바로가기를 넣기

| 파일 | 하는 일 |
|---|---|
| `install.bat` | 가상환경과 패키지 설치 |
| `start.bat` | 앱 실행, 접속 주소 표시 (창을 닫으면 앱이 꺼짐) |
| `open-firewall.bat` | 8501 포트 허용 (관리자 권한) |
| `backup.bat` | `data` 폴더를 `backups/날짜.zip`으로 백업 |
| `update.bat` | 백업 후 최신 코드 받기 (Git 필요) |

주의: PC가 절전 모드로 들어가면 팀원이 접속할 수 없습니다. 설정 → 전원에서 절전을 '안 함'으로 바꿔 주세요.

## 배포 시 주의
- 데이터(계정, 글, 이미지)는 `data/` 폴더의 SQLite와 파일에 저장됩니다. Streamlit Community Cloud는 재시작하면 파일이 지워지므로, 팀이 계속 쓰려면 디스크가 유지되는 서버(사무실 PC, VPS, Railway/Render의 볼륨 등)에 올리세요.
- 로그인 상태는 브라우저 탭 세션에만 유지됩니다(새로고침 시 다시 로그인).

## 구조
```
app.py                  로그인, 메뉴
views/                  화면 (home, keywords, competitors, write, posts, admin)
blogapp/
  db.py                 SQLite (사용자, 설정, 글, 사용량)
  auth.py               비밀번호 해시, 로그인
  config.py             API 키/모델 설정 (환경변수 > secrets > 관리자 설정)
  naver_api.py          검색광고 API, 검색 API, 키워드 등급
  competitor.py         상위 글 본문 분석
  ai.py                 Gemini 글/이미지 생성
  render.py             HTML/텍스트/ZIP 변환
  workflow.py           이미지 생성/교체 작업
tools/naver_upload.py   내 PC용 네이버 반자동 업로더
tests/                  단위 테스트 (pytest)
```
