# Reuse the local mod's existing NBVX country-property interface.
.intel_syntax noprefix
.text
.set origin, 0x38b8000
.set token_lock, begin+0x369ff58-origin
begin:
    jmp nbx_property
old_property:
    jmp begin-0x2000+0x30
.org 0x10
    test r8d, 0x8000
    jnz nbx_select
    jmp begin-0x2000+0x50

nbx_lock:
    lea rcx, [rip+token_lock]
    jmp begin+0x25741d0-origin
nbx_unlock:
    lea rcx, [rip+token_lock]
    jmp begin+0x25742f0-origin
nbx_translate: jmp begin+0x22b8a70-origin
nbx_lookup:    jmp begin+0x24296c0-origin
nbx_copy:      jmp begin+0x11f9c0-origin
nbx_value:     jmp begin+0x05a68b0-origin
nbx_words:
    lea rax, [rip+.Ltags]
    ret
nbx_base_keys:
    lea rax, [rip+.Lkeys]
    ret
.include "seven_impl.s"
.include "seven_tables.s"
