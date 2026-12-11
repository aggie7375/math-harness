import Std
set_option autoImplicit false
theorem HarnessResult : (¬ (∀ n : Nat, let p := n*n+n+41; 1 < p ∧ ∀ d : Nat, d ∣ p → d = 1 ∨ d = p)) := by
  intro h
  have bad : 41 = 1 ∨ 41 = 40*40+40+41 := (h 40).2 41 ⟨41, by rfl⟩
  exact (by decide : ¬ (41 = 1 ∨ 41 = 40*40+40+41)) bad
