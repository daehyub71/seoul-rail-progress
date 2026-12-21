# codex 가 ego lite 로 연 창을 배치가 끝날 때 닫는다 (daily_update.sh · monthly_leads.sh 가 source 한다).
# codex 는 웹 글을 읽으려고 스스로 창을 열 수 있고, 닫지 않으면 ego lite 에 「Need your action」 이 남는다.
# 창 이름을 배치가 정해 주고 그 이름의 창만 닫는다 — 사용자나 다른 배치의 창은 건드리지 않는다.

# 지시문(stdin) 뒤에 창 이름 규칙을 붙여 내보낸다. $1 = 창 이름
with_ego_rule() {
  cat
  printf '\n\n브라우저 규칙: ego-browser 를 쓸 때는 작업 공간(task space)을 하나만 만들고 이름은 정확히 "%s" 로 한다. 다 쓰면 답을 쓰기 전에 task.finish({ keep: [] }) 로 닫는다. 이 규칙은 답에 적지 않는다.\n' "$1"
}

# 이름이 $1 인 에이전트 창이 남아 있으면 닫는다. 실패하거나 30초를 넘겨도 배치는 계속한다.
close_ego_space() {
  command -v ego-browser >/dev/null 2>&1 || return 0
  perl -e 'alarm 30; exec @ARGV' ego-browser nodejs >/dev/null 2>&1 <<JS || true
const NAME = "$1";
const left = (await listTaskSpaces()).filter((s) => s.name === NAME && s.createdBy === "agent");
for (const s of left) {
  if (s.ownership === "user") continue;
  const task = s.ownership === "agentDelegatedToUser" ? await takeOverTaskSpace(NAME) : await useTaskSpace(NAME);
  await task.finish({ keep: [] });
}
JS
}
