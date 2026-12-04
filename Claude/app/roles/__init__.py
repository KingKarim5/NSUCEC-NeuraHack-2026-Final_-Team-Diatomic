"""Intelligence roles. Each role exposes run(ctx) -> {dma_id: RoleOutput dict}.

RoleOutput keys: role, score (0-1), confidence (0-1), patterns [ {type,label,evidence} ],
evidence [str], features {..}, caveats [str].
"""
