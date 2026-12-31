-- 이메일 신청, 메일 발송 기록, 방문 숫자를 담는 표. 서버가 처음 쓸 때 저절로 만든다. 직접 실행할 필요는 없다.

-- 신청한 사람. 이메일마다 한 줄이고, 받을 안내가 하나도 없으면 지운다.
-- *_agreed는 동의한 때, *_stopped는 그만 받겠다고 한 때. discount가 1이면 출시 할인 대상. told는 확인 메일을 보낸 때.
-- code는 메일 속 수신거부 주소에 쓰는 무작위 글자. 주소에 이메일이 드러나지 않게 한다.
create table if not exists signups (
  email text primary key, code text not null unique, applied text not null, notice text not null,
  privacy_agreed text not null, transfer_agreed text not null, launch_agreed text, launch_stopped text,
  news_agreed text, news_stopped text, discount integer not null, told text, changed text not null);

-- 한곳에서 짧은 시간에 몇 번 신청했는지. who는 인터넷 주소를 알아볼 수 없게 바꾼 값이고 하루 안에 지운다.
create table if not exists tries (who text not null, hour text not null, n integer not null, primary key (who, hour));

-- 보낸 안내 메일. 같은 편지를 한 사람에게 두 번 보내지 않게 한다. 이메일 대신 code만 적는다.
create table if not exists sends (letter text not null, code text not null, state text not null, at text not null, primary key (letter, code));

-- 운영자가 구독자 정보를 보거나 고친 기록
create table if not exists admin_log (at text not null, did text not null, n integer not null);

-- 방문, 추천, 다운로드, 공유, 신청 숫자. 누구인지 알 수 있는 정보는 없다.
create table if not exists counts (
  day text not null, what text not null, source text not null, medium text not null, campaign text not null, n integer not null,
  primary key (day, what, source, medium, campaign));
