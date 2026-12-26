# Test executable only. Link the production assembly against typed local mocks.
.intel_syntax noprefix
.set NBX, 1
.set NBX_TEST, 1
.set tokens_ready, test_tokens
.set token_count, test_tokens + 4
.set token_lock, test_tokens + 40
.set token_strings, test_tokens + 48
.include "live_12021.s"

# Put the input string and result in the same stack slots as the text reader.
.globl resolve
.seh_proc resolve
resolve:
    push r12
    .seh_pushreg r12
    sub rsp, 0x60
    .seh_stackalloc 0x60
    .seh_endprologue
    mov r12d, -1
    movups xmm0, [rcx]
    movups xmm1, [rcx+16]
    movups [rsp+0x40], xmm0
    movups [rsp+0x50], xmm1
    call nbv_property
    mov eax, [rsp+0x3c]
    add rsp, 0x60
    pop r12
    ret
.seh_endproc

.globl render
.seh_proc render
render:
    push rbp
    .seh_pushreg rbp
    sub rsp, 0x8b0
    .seh_stackalloc 0x8b0
    .seh_endprologue
    lea rbp, [rsp+0x20]
    mov [rbp+0x880], r9
    call nbv_country
    add rsp, 0x8b0
    pop rbp
    ret
.seh_endproc
