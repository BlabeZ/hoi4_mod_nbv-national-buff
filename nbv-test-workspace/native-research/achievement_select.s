# Additional read-only code for the pinned local single-player build.
# One aligned 32-bit observation in a separate, non-executable zero-fill section.
.intel_syntax noprefix
.text
.set origin, 0x38b6000
.set decision, begin + 0x1000
.set mounts, begin + 0x36a2170 - origin
begin:
.seh_proc apply_rules
apply_rules:
    sub rsp, 40
    .seh_stackalloc 40
    .seh_endprologue
    # The engine has checked that its own rules exist and allocated a
    # 32-byte buffer. Select the 23-byte name, leaving its size unchanged.
    mov rcx, rax
    lea rdx, [rip+mounts]
    call nbv_select_rules
    mov [rip+decision], eax
    add rsp, 40
    ret
.seh_endproc

# Expose the decision through the existing read-only country text interface.
# The mode is observed by the startup log, never read to decide a later load.
.org 0x30
gate_property:
    cmp dword ptr [rcx+4], 0x65746147  # Gate
    jne old_property
    cmp byte ptr [rcx+8], 'X'
    jne old_property
    mov eax, 0x44007f00
    ret
old_property:
    jmp begin - 0x1000 + 0x6c6
.org 0x50
gate_select:
    cmp r8d, 0x44007f00
    jne old_select
    xor eax, eax
    cmp qword ptr [rdx+24], 15
    jne done
    cmp qword ptr [rdx+16], 0
    jne done
    mov ecx, [rip+decision]
    cmp ecx, 2
    jne inactive
    movabs rcx, 0x00616c6c696e6176  # vanilla
    mov [rdx], rcx
    mov qword ptr [rdx+16], 7
done:
    ret
inactive:
    cmp ecx, 1
    jne unavailable
    mov dword ptr [rdx], 0x0066666f
    mov qword ptr [rdx+16], 3
    ret
unavailable:
    mov dword ptr [rdx], 0x00612f6e
    mov qword ptr [rdx+16], 3
    ret
old_select:
    jmp begin - 0x1000 + 0x789

# HOI4's own mounted filesystem, not Windows search paths.
PHYSFS_getRealDir:      jmp begin + 0x2583df0 - origin
PHYSFS_enumerateFiles:  jmp begin + 0x2583350 - origin
PHYSFS_freeList:        jmp begin + 0x2583560 - origin
PHYSFS_isDirectory:     jmp begin + 0x2584370 - origin
PHYSFS_openRead:        jmp begin + 0x2584a20 - origin
PHYSFS_fileLength:      jmp begin + 0x2583500 - origin
PHYSFS_close:           jmp begin + 0x25829c0 - origin
.include "decision.s"
