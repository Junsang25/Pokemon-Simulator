"""플레이어(에이전트) 구현. 새 AI는 Player 를 상속해 세 메서드만 구현하면 된다."""
import random
from .battle import Action, Mon
from .dex import get_dex
from .team import PokemonSet


class Player:
    def choose_team(self, battle, side):
        raise NotImplementedError

    def choose_action(self, battle, side) -> Action:
        raise NotImplementedError

    def choose_switch(self, battle, side) -> int:
        raise NotImplementedError


class RandomPlayer(Player):
    def __init__(self, seed=None):
        self.rng = random.Random(seed)

    def choose_team(self, battle, side):
        return self.rng.sample(range(len(battle.sides[side].team)), battle.rules.pick)

    def choose_action(self, battle, side):
        return self.rng.choice(battle.legal_actions(side))

    def choose_switch(self, battle, side):
        return self.rng.choice(battle.sides[side].bench())


def _guess_mon(species, rules):
    """상대 포켓몬 추정: 공개 정보만 사용 (무보정, SP 0)."""
    dex = get_dex()
    moves = ['tackle']
    return Mon(PokemonSet(species=species, moves=moves, ability=dex.species[species]['abilities']['0']), rules)


class HeuristicPlayer(Player):
    """기준선 AI: 현재 상대에게 기대 데미지가 가장 큰 기술 선택, 불리하면 교체.
    상대 정보는 battle.observe() 로 얻을 수 있는 것만 사용한다."""

    def __init__(self, seed=None, mega=True):
        self.rng = random.Random(seed)
        self.mega = mega

    def _foe_mon(self, battle, side):
        obs = battle.observe(side)['foe']['active']
        m = _guess_mon(obs['species'], battle.rules)
        m.hp = max(1, int(m.maxhp * obs['hp_pct'] / 100))
        m.boosts = dict(obs['boosts'])
        m.status = obs['status']
        if obs['ability']:
            m.ability = obs['ability']
        return m

    def _best_damage(self, battle, me, foe):
        best, best_slot = -1, None
        for k, (mid, pp) in enumerate(me.moves):
            if pp <= 0:
                continue
            lo, hi = battle.damage_range(me, foe, mid)
            acc = battle.dex.moves[mid]['accuracy']
            acc = 100 if acc is True else acc
            exp = (lo + hi) / 2 * acc / 100
            if exp > best:
                best, best_slot = exp, k
        return best, best_slot

    def _threat(self, battle, foe, mine):
        """상대(추정)가 내 포켓몬에게 줄 수 있는 최대 STAB 위협 비율."""
        worst = 0.0
        for t in foe.types:
            eff = battle.dex.effectiveness(t, mine.effective_types())
            worst = max(worst, eff)
        return worst

    def choose_team(self, battle, side):
        me = battle.sides[side]
        foe_species = [p.species for p in battle.foe(side).team]
        scores = []
        for i, p in enumerate(me.team):
            m = Mon(p, battle.rules)
            s = 0.0
            for fs in foe_species:
                f = _guess_mon(fs, battle.rules)
                dmg, _ = self._best_damage(battle, m, f)
                s += min(1.0, dmg / f.maxhp) - 0.5 * self._threat(battle, f, m) / 2
            scores.append((s + self.rng.random() * 0.1, i))
        scores.sort(reverse=True)
        return [i for _, i in scores[:battle.rules.pick]]

    def choose_action(self, battle, side):
        legal = battle.legal_actions(side)
        me = battle.sides[side].active
        foe = self._foe_mon(battle, side)
        dmg, slot = self._best_damage(battle, me, foe)
        moves = [a for a in legal if a.kind == 'move']
        # 불리 매치업이면 교체 고려
        threat = self._threat(battle, foe, me)
        if threat >= 2 and dmg < foe.hp * 0.5 and me.hp_pct < 90 or not moves:
            sw = [a for a in legal if a.kind == 'switch']
            if sw:
                best = min(sw, key=lambda a: self._threat(battle, foe, battle.sides[side].mons[a.index]))
                if self._threat(battle, foe, battle.sides[side].mons[best.index]) < threat:
                    return best
        cand = [a for a in moves if a.index == slot] or moves
        if self.mega:
            mega = [a for a in cand if a.mega]
            if mega:
                return mega[0]
        return [a for a in cand if not a.mega][0] if any(not a.mega for a in cand) else cand[0]

    def choose_switch(self, battle, side):
        foe = self._foe_mon(battle, side)
        bench = battle.sides[side].bench()
        return min(bench, key=lambda i: self._threat(battle, foe, battle.sides[side].mons[i]) -
                   min(1, self._best_damage(battle, battle.sides[side].mons[i], foe)[0] / foe.maxhp))


class HumanPlayer(Player):
    """터미널에서 직접 대전 (4단계 확인용)."""

    def choose_team(self, battle, side):
        dex = battle.dex
        print('\n[상대 파티] ' + ', '.join(dex.name_species(p.species) for p in battle.foe(side).team))
        for i, p in enumerate(battle.sides[side].team):
            print(f'  {i}: {dex.name_species(p.species)} @{dex.name_item(p.item) if p.item else "-"} '
                  f'[{", ".join(dex.name_move(m) for m in p.moves)}]')
        while True:
            try:
                picks = [int(x) for x in input('선출 3마리 번호 (첫 번째가 선봉, 예: 0 3 5): ').split()]
                if len(picks) == battle.rules.pick and len(set(picks)) == len(picks):
                    return picks
            except ValueError:
                pass

    def choose_action(self, battle, side):
        dex = battle.dex
        me = battle.sides[side]
        foe = battle.foe(side).active
        print(f'\n내 {me.active.name} HP {me.active.hp}/{me.active.maxhp}  vs  상대 {foe.name} {foe.hp_pct:.0f}%')
        legal = battle.legal_actions(side)
        for j, a in enumerate(legal):
            if a.kind == 'move':
                name = '발버둥' if a.index < 0 else dex.name_move(me.active.moves[a.index][0])
                pp = '' if a.index < 0 else f' (PP {me.active.moves[a.index][1]})'
                print(f'  {j}: {name}{pp}{" +메가진화" if a.mega else ""}')
            else:
                m = me.mons[a.index]
                print(f'  {j}: 교체 -> {m.name} HP {m.hp}/{m.maxhp}')
        while True:
            try:
                return legal[int(input('행동 번호: '))]
            except (ValueError, IndexError):
                pass

    def choose_switch(self, battle, side):
        me = battle.sides[side]
        for i in me.bench():
            print(f'  {i}: {me.mons[i].name} HP {me.mons[i].hp}/{me.mons[i].maxhp}')
        while True:
            try:
                i = int(input('내보낼 포켓몬 번호: '))
                if i in me.bench():
                    return i
            except ValueError:
                pass
