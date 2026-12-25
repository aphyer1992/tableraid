// Whether the Activate button is live for this hero (once it's the hero turn with nothing
// pending). Shared by the button and the Enter/Space shortcut. The server checks it again.
export function canActivateHero(hero) {
  const isDead = hero.is_dead ?? hero.current_health <= 0
  return !isDead && !hero.activated && hero.can_activate !== false &&
    hero.current_energy >= (hero.activation_cost ?? 0)
}
