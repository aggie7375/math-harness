# SIMULATION ONLY

**demo_complete**

Never publish this exercise.

No publication. Check sources and internal reviews independently.

Lean evidence

{"axioms":[],"export_sha256":"55fbb2b378840f2e39a49ee203652a3136abb38dc7bc47a670ff4e8c419a48f3","library":"Std","readback":"'HarnessResult' does not depend on any axioms\nHarnessResult : ¬∀ (n : Nat),\n    have p := n * n + n + 41;\n    1 < p ∧ ∀ (d : Nat), d ∣ p → d = 1 ∨ d = p","semantic_review":"internal pass","source_sha256":"2b0a079c6a248f665665f1aeabec1f99b27ea8efbc2bb9ada1c4dfbc7e497732","steps":{"audit":{"exit":0,"log_sha256":"ab5a7e577d27781e94995773a29d3dfa2730fdf3813df4c65e9d75ed0f34ade0"},"compile":{"exit":0,"log_sha256":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},"export":{"exit":0,"log_sha256":"e408291d434145579a71a72b4000cb121b4e2f856f53a90d2889313221f0be4f"},"independent":{"exit":0,"log_sha256":"44bf70747e6c71e0b98c745275ca2ee7debd224c63e5d40c6acae200bb9c805a"},"replay":{"exit":0,"log_sha256":"c0413d922d71625f4235f08c7186a5ab4b2dc46d0a3396c4dcd8dd64b450c399"}},"version":"Lean (version 4.35.0, arm64-apple-darwin24.6.0, commit eb6cafb7290e8bd5f2937522d8d804f58f02bafc, Release)"}

## screen

SHA-256 4a5eefa0e4a5acfa46779a603eaf08a90e2004fcbb31739ba7b83aefb8b79bf5

### decision

select

### comparison

Fixed exercise.

### identity

training#euler

### primary

https://example.org/training

### statement

Training only. Is n²+n+41 prime for every integer n ≥ 0?

### impact

Training only.

### attack

Look at multiples of 41.

## before

SHA-256 c2e400d5ed9f00e0882be852ee5357caefacc836567304757922545a8daad4f3

### decision

clear

### source match

Synthetic exception.

### search log

https://example.org/training (placeholder)

### closest

This is a known exercise.

### limits

No live search.

## branch0-1

SHA-256 ea98a4a875577fbacc0ce82e8b7df90a655fa2dcbfe5c80a8ee9edffce85b07b

### decision

delegate

### claim

Euler polynomial exercise

### proof

Investigating

### checks

Elementary arithmetic

### boundary

No claim of novelty

### next step

Check the factors

### experiment

none

### arguments

[]

### difficulty

easy

### lemmas

[{"needs":[],"task":"Factor n²+n"},{"needs":[0],"task":"Evaluate the factored form at n=40"}]

## branch1-1

SHA-256 b8fc12a1255961785aeca561fcd6743b9e52ed361afc24ca0b4858025cca9d8c

### decision

experiment

### claim

Euler polynomial exercise

### proof

Investigating

### checks

Elementary arithmetic

### boundary

No claim of novelty

### next step

Check the factors

### experiment

composite

### arguments

[[41,1,1],0,50]

### difficulty

easy

### lemmas

[]

## branch1-2

SHA-256 d2d4fe62b7480490d00657252c6d4cc5e70384ebcb4bc75c57073fb27793d661

### decision

candidate

### claim

Euler polynomial exercise

### proof

At n=40 both factors are 41. So the statement is false.

### checks

Elementary arithmetic

### boundary

No claim of novelty

### next step

Check the factors

### experiment

none

### arguments

[]

### difficulty

easy

### lemmas

[]

## branch0L0-1

SHA-256 660e444b2f1dc10e7961e82f8a44d25d6f6dee5580bbd3b052aa2cc2a7632a11

### decision

candidate

### claim

Euler polynomial exercise

### proof

n²+n = n(n+1).

### checks

Elementary arithmetic

### boundary

No claim of novelty

### next step

Check the factors

### experiment

none

### arguments

[]

### difficulty

easy

### lemmas

[]

## referee-0

SHA-256 9050457f1839d11d98e3cd1455b1082e9b3ffb94eaff7568bbe78e992412abeb

### decision

gap

### readback

Training only. Is n²+n+41 prime for every integer n ≥ 0?

### critical steps

Arithmetic holds.

### objections

State why 41 is proper.

### repair

Supply inequalities.

## repair-0

SHA-256 715d2fccb5f93d0321f5b6468b52517b5fa832dc958702a20bde04aedbd0c08d

### decision

candidate

### claim

False.

### proof

40²+40+41=41². Since 1 < 41 < 1681 the divisor is proper.

### checks

Exact.

### boundary

One witness.

### next step

Done.

## referee-1

SHA-256 b2366dcdf2ede54ac80309549c23378ee74f22c3183cd504129bb09343849437

### decision

pass

### readback

Training only. Is n²+n+41 prime for every integer n ≥ 0?

### critical steps

1 < 41 < 1681.

### objections

None.

### repair

None.

## check-1

SHA-256 4b9f8e870b15476cdc89348caba208bb532031c01ea6e79e12bd0d59a4702956

### decision

pass

### method

Congruence

### reproduction

40 ≡ −1 mod 41.

### results

0 mod 41 at 40, unlike 39.

### limitations

One witness suffices.

## refresh

SHA-256 c2e400d5ed9f00e0882be852ee5357caefacc836567304757922545a8daad4f3

### decision

clear

### source match

Synthetic exception.

### search log

https://example.org/training (placeholder)

### closest

This is a known exercise.

### limits

No live search.

## root

SHA-256 bac246ca0718bf5fc71643dd342100754665dbcf67374b19ed0056e749e3a94e

### decision

ready

### scope

Training only.

### dependency audit

Elementary arithmetic.

### credit

Known polynomial.

### lean plan

Exhibit divisor 41.

### handoff

Never publish this exercise.

## lean-0

SHA-256 7abe0d06cac377f5b7e4d7ffe2f5b571c5d9fd4989cc2d1385ee213ac5629a18

### decision

submit

### proposition

¬ (∀ n : Nat, let p := n*n+n+41; 1 < p ∧ ∀ d : Nat, d ∣ p → d = 1 ∨ d = p)

### body

rfl

### reason

Exercise in negating primality.

## lean-1

SHA-256 6ea24da5745636b8593f96608ffca35decab2de02d8b9833344475c4cb5629bc

### decision

submit

### proposition

¬ (∀ n : Nat, let p := n*n+n+41; 1 < p ∧ ∀ d : Nat, d ∣ p → d = 1 ∨ d = p)

### body

intro h
have bad : 41 = 1 ∨ 41 = 40*40+40+41 := (h 40).2 41 ⟨41, by rfl⟩
exact (by decide : ¬ (41 = 1 ∨ 41 = 40*40+40+41)) bad

### reason

Exercise in negating primality.

## equivalence

SHA-256 b29e873e3a297cf064afb3933f78fe7aede36b5f036793112c16077c479fcf7d

### decision

pass

### readback

The universal prime condition fails.

### obligations

Inspect domain and divisor conditions.
