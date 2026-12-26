# HOI4 1.20.2.1 Windows x64, single-player country localization extension.
# This section is read/execute only. All addresses are relative to its start.
# Two country-text functions and three leaf helpers. No retained game objects.
.intel_syntax noprefix
.text
.global nbv_property, nbv_country
.ifndef NBX_TEST
.set image_end,       0x38b5000
.set properties,      nbv_property + 0x1b2b3a0 - image_end
.set describe,        nbv_property + 0x05a2180 - image_end
.set value,           nbv_property + 0x05a68b0 - image_end
.set format_value,    nbv_property + 0x05a4ee0 - image_end
.set modifiers,       nbv_property + 0x33edb50 - image_end
.set tokens_ready,    nbv_property + 0x369ff30 - image_end
.set token_count,     nbv_property + 0x369ff34 - image_end
.set token_lock,      nbv_property + 0x369ff58 - image_end
.set token_strings,   nbv_property + 0x369ff60 - image_end
.set read_begin,      nbv_property + 0x25741d0 - image_end
.set read_end,        nbv_property + 0x25742f0 - image_end
.endif
.set source_flag,     0x40000000
.set page_flag,       0x20000000
.set stat_flag,       0x10000000
.set calc_flag,       0x08000000
.set precision_tag,   0x4e425605
.set rows_per_page,   5
.set extra_space,     0
.ifdef NBX
.set extra_space,     0xd0
.endif

# Called only on a miss in the vanilla country property list.
# The property CString is at the caller's rsp+40h. Its result slot is rsp+3ch.
# As in GetTokenKey, use the current token strings under the game's read lock.
.seh_proc nbv_property
nbv_property:
    push rbx
    .seh_pushreg rbx
    push rsi
    .seh_pushreg rsi
    push rdi
    .seh_pushreg rdi
    sub rsp, 32
    .seh_stackalloc 32
    .seh_endprologue
    mov ebx, r12d                       # preserve vanilla miss (-1)
    lea rsi, [rsp+0x80]
    mov rdi, [rsi+16]
    cmp rdi, 8
    jbe .Lreturn
    cmp rdi, 263
    ja .Lreturn
    cmp qword ptr [rsi+24], 15
    cmova rsi, [rsi]
.ifdef NBX
    # Nine byte catalogue queries are late-bound, including after a save load.
    cmp rdi, 9
    jne .Llegacy
    cmp dword ptr [rsi], 0x5856424e     # NBVX
    jne .Llegacy
    mov rcx, rsi
    call nbx_property
    mov ebx, eax
    jmp .Lreturn
.Llegacy:
    # NBVHnnn_ uses the saved value of metric nnn. Resolve the modifier
    # first so an absent definition never appears as a confirmed zero.
    cmp dword ptr [rsi], 0x4856424e
    jne .Lregular
    cmp byte ptr [rsi+7], 95
    jne .Lreturn
    xor ecx, ecx
    mov edx, 4
.Lmetric:
    movzx eax, byte ptr [rsi+rdx]
    sub eax, 48
    cmp eax, 9
    ja .Lreturn
    imul ecx, ecx, 10
    add ecx, eax
    inc edx
    cmp edx, 7
    jne .Lmetric
    test ecx, ecx
    jz .Lreturn
    shl ecx, 16
    or ecx, source_flag+calc_flag+page_flag
    jmp .Lmatched
.Lregular:
.endif
    movabs rax, 0x5f6576694c56424e      # NBVLive_
    mov ecx, source_flag
    cmp [rsi], rax
    je .Lmatched
    movabs rax, 0x5f6567615056424e      # NBVPage_
    mov ecx, source_flag+page_flag
    cmp [rsi], rax
    je .Lmatched
    movabs rax, 0x5f7461745356424e      # NBVStat_
    mov ecx, source_flag+stat_flag
    cmp [rsi], rax
    je .Lmatched
    movabs rax, 0x5f636c614356424e      # NBVCalc_
    mov ecx, source_flag+calc_flag
    cmp [rsi], rax
    jne .Lreturn
.Lmatched:
    mov [rsp+0x7c], ecx
    add rsi, 8
    sub rdi, 8
    mov ebx, source_flag                # unknown modifier (distinct from empty)
    cmp byte ptr [rip+tokens_ready], 0
    je .Lreturn
    lea rcx, [rip+token_lock]
    call read_begin
    mov r10, [rip+token_strings]
    mov r11d, [rip+token_count]
    mov rdx, [rip+modifiers]
    mov r9d, [rip+modifiers+12]
    test r10, r10
    jz .Lunlock
    test r11d, r11d
    jle .Lunlock
    test rdx, rdx
    jz .Lunlock
    cmp r9d, 1
    jle .Lunlock
    cmp r9d, calc_flag
    jae .Lunlock
    mov r8d, 1
.Lnext:
    add rdx, 120                        # skip the reserved entry zero
    cmp [rdx+0x6c], r8d
    jne .Lskip
    mov eax, [rdx+0x70]                 # script token, not the localization key
    cmp eax, r11d
    jae .Lskip
    shl rax, 5
    add rax, r10
    cmp [rax+16], rdi
    jne .Lskip
    cmp qword ptr [rax+24], 15
    cmova rax, [rax]
    mov rcx, rdi
.Lcompare:
    mov bl, [rax+rcx-1]
    cmp bl, [rsi+rcx-1]
    jne .Ldifferent
    dec rcx
    jnz .Lcompare
    mov ebx, [rsp+0x7c]
.ifdef NBX
    # The 10-bit saved metric number occupies bits 16..25 of a held
    # query only. Reject unrepresentable indices instead of wrapping.
    test ebx, 0x03ff0000
    jz .Lresolved
    cmp r8d, 65535
    ja .Ldifferent
.Lresolved:
.endif
    or ebx, r8d
    jmp .Lunlock
.Ldifferent:
    mov ebx, source_flag
.Lskip:
    inc r8d
    cmp r8d, r9d
    jb .Lnext
.Lunlock:
    lea rcx, [rip+token_lock]
    call read_end
.Lreturn:
    mov [rsp+0x7c], ebx
    add rsp, 32
    pop rdi
    pop rsi
    pop rbx
    ret
.seh_endproc

# The localization caller has resolved the country and initialized an empty
# CString. Vanilla properties keep the original dispatch. Only our flag selects
# the native modifier description, with the same parameters as CModifierEntry.
.p2align 4
.seh_proc nbv_country
nbv_country:
    sub rsp, 0x58
    .seh_stackalloc 0x58
    .seh_endprologue
    test r8d, source_flag
    jne .Lsource
    call properties
    jmp .Ldone
.Lsource:
.ifdef NBX
    test r8d, 0x04000000
    jz .Ldirect
    mov [rsp+0x40], rcx
    mov [rsp+0x48], rdx
    mov r9, [rbp+0x880]
    lea rax, [rip+modifiers]
    mov [rsp+0x20], rax
    lea rax, [rip+tokens_ready]
    mov [rsp+0x28], rax
    call nbx_select
    mov r8d, eax
    mov rcx, [rsp+0x40]
    mov rdx, [rsp+0x48]
    mov rax, rdx
    test r8d, r8d
    jz .Ldone
.Ldirect:
.endif
    mov [rsp+0x50], r8d
    and r8d, calc_flag-1
.ifdef NBX
    test dword ptr [rsp+0x50], calc_flag
    jz .Lcheckid
    test dword ptr [rsp+0x50], page_flag
    jz .Lcheckid
    and r8d, 65535
.Lcheckid:
    test r8d, r8d
.endif
    jz .Lunknown
    cmp r8d, [rip+modifiers+12]
    jae .Lunknown
    test rcx, rcx
    jz .Lunknown
    add rcx, 0x5b8                      # country's own modifier group
    test dword ptr [rsp+0x50], calc_flag
    jnz .Ltotal
    mov r9d, 100000                     # 1.0 fixed point
    xor eax, eax
    mov qword ptr [rsp+0x20], precision_tag
    mov qword ptr [rsp+0x28], -1        # expand all contributor levels
    mov [rsp+0x30], rax
    mov [rsp+0x38], rax
    mov [rsp+0x40], rax
    mov [rsp+0x48], rax
    call describe                       # game constructs the returned CString
    mov rdx, rax
    mov r8, [rdx+16]
    mov rcx, rdx
    cmp qword ptr [rdx+24], 15
    cmova rcx, [rdx]
.Ltrim:
    test r8, r8
    jz .Lempty
    cmp byte ptr [rcx+r8-1], 10
    jne .Lview
    dec r8
    mov byte ptr [rcx+r8], 0
    mov [rdx+16], r8
    jmp .Ltrim
.Lempty:
    mov dword ptr [rcx], 0x009480e2     # UTF-8 horizontal line
    mov qword ptr [rdx+16], 3
.Lview:
    test dword ptr [rsp+0x50], page_flag+stat_flag
    jz .Ldone
    # Use the same country variable context as the localization caller.
    # A missing cursor denotes page zero. No pointers survive this call.
    mov eax, [rsp+0x50]
    mov [rsp+0x48], eax
    mov [rsp+0x50], rdx
    mov qword ptr [rsp+0x40], 0
    mov rcx, [rbp+0x880]
    test rcx, rcx
    jz .Lcursor
    movabs rax, 0x656761705f6c626e      # "nbl_page", inline MSVC string
    mov [rsp+0x20], rax
    mov qword ptr [rsp+0x28], 0
    mov qword ptr [rsp+0x30], 8
    mov qword ptr [rsp+0x38], 15
    lea r8, [rsp+0x20]
    lea rdx, [rsp+0x40]
    mov rax, [rcx]
    call qword ptr [rax+0x20]
.Lcursor:
    mov rdx, [rsp+0x50]
    mov rcx, rdx
    cmp qword ptr [rdx+24], 15
    cmova rcx, [rdx]
    mov r8, [rdx+16]
    # Count the lines that are currently present, including any native headings.
    mov rax, rows_per_page
    mov r9, r8
.Lcount:
    dec r9
    cmp byte ptr [rcx+r9], 10
    jne .Lcount_next
    inc rax
.Lcount_next:
    test r9, r9
    jnz .Lcount
    xor edx, edx
    mov r9d, rows_per_page
    div r9
    mov r10, rax                        # pages >= 1
    mov rax, [rsp+0x40]
    cqo
    mov r9d, 100000
    idiv r9
    cqo
    idiv r10
    test rdx, rdx
    jns .Lpositive
    add rdx, r10                        # allow backwards wrapping
.Lpositive:
    test dword ptr [rsp+0x48], stat_flag
    jnz .Lcounter
    imul rdx, rdx, rows_per_page
    xor eax, eax
    test rdx, rdx
    jz .Lcopy_page
.Lskip_rows:
    inc rax
    cmp byte ptr [rcx+rax-1], 10
    jne .Lskip_rows
    dec rdx
    jnz .Lskip_rows
.Lcopy_page:
    mov r9d, rows_per_page
    xor edx, edx
.Lcopy_char:
    mov r11b, [rcx+rax]
    cmp r11b, 10
    jne .Lwrite_char
    dec r9d
    jz .Lfinish
.Lwrite_char:
    mov [rcx+rdx], r11b                 # bounded left shift, preserve UTF-8
    inc rdx
    inc rax
    cmp rax, r8
    jb .Lcopy_char
    jmp .Lfinish
.Lcounter:
    # Two positive integers of at most six digits and a separator always fit
    # the original CString's minimum 15-byte capacity.
    cmp r10, 999999
    ja .Linvalid_count
    lea rax, [rdx+1]
    mov r9d, 10
    xor r11d, r11d
.Ldigits:
    xor r8d, r8d
.Lpush_digit:
    xor edx, edx
    div r9
    add dl, 48
    mov [rsp+0x20+r8], dl
    inc r8
    test rax, rax
    jnz .Lpush_digit
.Lpop_digit:
    dec r8
    mov dl, [rsp+0x20+r8]
    mov [rcx+r11], dl
    inc r11
    test r8, r8
    jnz .Lpop_digit
    mov rdx, r11
    test r10, r10
    jz .Lfinish
    mov dword ptr [rcx+r11], 0x00202f20 # " / "
    add r11, 3
    mov rax, r10
    xor r10d, r10d
    jmp .Ldigits
.Linvalid_count:
    mov byte ptr [rcx], 63
    mov edx, 1
.Lfinish:
    mov byte ptr [rcx+rdx], 0
    mov rax, [rsp+0x50]
    mov [rax+16], rdx
    jmp .Ldone
.Ltotal:
    # The same country modifier group supplies the total and the breakdown.
    # Use the game's aggregate, including its caps, not a sum of display text.
    mov [rsp+0x40], rcx
    mov [rsp+0x48], rdx
.ifdef NBX
    test dword ptr [rsp+0x50], page_flag
    jz .Lcurrent
    mov rcx, [rbp+0x880]
    test rcx, rcx
    jz .Lunknown
    mov rax, [rcx]
    test rax, rax
    jz .Lunknown
    cmp qword ptr [rax+0x20], 0
    je .Lunknown
    mov edx, [rsp+0x50]
    shr edx, 16
    and edx, 1023
    call nbx_snapshot
    mov r9, rax
    movzx r8d, word ptr [rsp+0x50]
    jmp .Lformat
.Lcurrent:
.endif
    lea rdx, [rsp+0x38]
    call value
    mov r9, [rax]
    mov r8d, [rsp+0x50]
    and r8d, calc_flag-1
.Lformat:
    mov rdx, [rsp+0x48]
    mov rcx, [rsp+0x40]
    mov qword ptr [rsp+0x20], precision_tag
    mov qword ptr [rsp+0x28], 1
    mov qword ptr [rsp+0x30], 0
    call format_value
    jmp .Ldone
.Lunknown:
    mov word ptr [rdx], 0x003f          # '?' in the already empty small string
    mov qword ptr [rdx+16], 1
    mov rax, rdx
.Ldone:
    add rsp, 0x58
    ret
.seh_endproc

# The game normally clamps the requested decimal count to a per-key default.
# Replay that operation for every vanilla call. For this panel only, use the
# minimum precision that preserves the fixed point contribution (1/100000).
# All three sites are immediately followed by a numeric formatter call.
.org 0x480+extra_space
nbv_percent:
    cmovl r8d, [rbp+0x6f]
    cmp dword ptr [rbp+0x6f], precision_tag
    jne .Lvanilla
    mov r8d, 3                          # already scaled by 100 for display
    jmp .Lprecision
.org 0x4a0+extra_space
nbv_number:
    cmovl r8d, [rbp+0x6f]
    cmp dword ptr [rbp+0x6f], precision_tag
    jne .Lvanilla
    mov r8d, 5
.Lprecision:
    mov r11, rdx
    mov rax, rdx
    mov r10d, 10
.Ltrailing:
    cqo
    idiv r10
    test rdx, rdx
    jnz .Lrestore
    dec r8d
    jnz .Ltrailing
.Lrestore:
    mov rdx, r11
.Lvanilla:
    ret

# The original caller passes false for "always show +" on individual rows.
# Seven of the 528 modifiers otherwise have no explicit sign when positive.
.org 0x4e0+extra_space
nbv_sign:
    cmp dword ptr [rbp+0x5f], precision_tag
    sete byte ptr [rsp+0x30]            # caller's rsp+28h plus our return address
    ret

.ifdef NBX
.balign 4
.ifndef NBX_TEST
# Non-owning bridges for the catalogue. Never call the localizer under a token lock.
nbx_lock:
    lea rcx, [rip+token_lock]
    jmp read_begin
nbx_unlock:
    lea rcx, [rip+token_lock]
    jmp read_end
nbx_translate:
    jmp nbv_property + 0x22b8a70 - image_end
nbx_lookup:
    jmp nbv_property + 0x24296c0 - image_end
nbx_copy:
    jmp nbv_property + 0x11f9c0 - image_end
.endif
.include "nbx_catalog.s"
.endif
