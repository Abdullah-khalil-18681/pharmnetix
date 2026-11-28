import { unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  EmptyState,
  Input,
  listContainer,
  listItem,
  PageHeader,
  rowClass,
  Skeleton,
  Table,
  TD,
  TH,
  THead,
  Tooltip,
} from "@pharmnetix/ui";
import { useQuery } from "@tanstack/react-query";
import {
  CircleCheck,
  CircleMinus,
  KeyRound,
  Lock,
  Pencil,
  Search,
  UserPlus,
  Users,
} from "lucide-react";
import { motion } from "motion/react";
import { useMemo, useState } from "react";
import { useMe } from "@/auth/context";
import { api, type UserOut } from "@/lib/api";
import { formatDateTime, formatRelative, initials } from "@/lib/format";
import { ROLE_TONE } from "@/lib/labels";
import { ResetPasswordDialog } from "./ResetPasswordDialog";
import { UserDialog } from "./UserDialog";

const usersQuery = {
  queryKey: ["users"],
  queryFn: () => unwrap(api.GET("/api/v1/users")),
};

type DialogState =
  | { kind: "closed" }
  | { kind: "create" }
  | { kind: "edit"; user: UserOut }
  | { kind: "reset"; user: UserOut };

export function UsersPage() {
  const me = useMe();
  const { data: users, isLoading } = useQuery(usersQuery);
  const [search, setSearch] = useState("");
  const [dialog, setDialog] = useState<DialogState>({ kind: "closed" });

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!users || !q) return users ?? [];
    return users.filter(
      (u) =>
        u.full_name.toLowerCase().includes(q) ||
        u.username.includes(q) ||
        u.role.name.toLowerCase().includes(q),
    );
  }, [users, search]);

  const closeDialog = () => setDialog({ kind: "closed" });

  return (
    <>
      <PageHeader
        icon={Users}
        title="Staff users"
        description="Accounts for the pharmacy team. Each person has exactly one role."
        actions={
          <>
            <div className="w-56">
              <Input
                icon={Search}
                placeholder="Search staff"
                aria-label="Search staff"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>
            <Button icon={UserPlus} onClick={() => setDialog({ kind: "create" })}>
              New user
            </Button>
          </>
        }
      />

      <Table>
        <THead>
          <tr>
            <TH>Name</TH>
            <TH>Role</TH>
            <TH>Status</TH>
            <TH>Last sign-in</TH>
            <TH className="w-24 text-right">
              <span className="sr-only">Actions</span>
            </TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            {Array.from({ length: 4 }, (_, i) => (
              <tr key={i} className={rowClass}>
                <TD colSpan={5}>
                  <Skeleton className="h-9 w-full" />
                </TD>
              </tr>
            ))}
          </tbody>
        ) : (
          <motion.tbody variants={listContainer} initial="hidden" animate="show" key={search}>
            {filtered.map((u) => (
              <motion.tr key={u.id} variants={listItem} className={rowClass}>
                <TD>
                  <div className="flex items-center gap-3">
                    <div className="grid size-9 shrink-0 place-items-center rounded-full bg-gradient-to-br from-indigo-100 to-brand-100 text-[12.5px] font-semibold text-brand-800 ring-1 ring-white">
                      {initials(u.full_name)}
                    </div>
                    <div className="min-w-0 leading-tight">
                      <p className="truncate font-medium text-slate-900">
                        {u.full_name}
                        {u.id === me.id && (
                          <span className="ml-1.5 text-xs font-normal text-slate-400">(you)</span>
                        )}
                      </p>
                      <p className="truncate text-[13px] text-slate-500">@{u.username}</p>
                    </div>
                  </div>
                </TD>
                <TD>
                  <Badge tone={ROLE_TONE[u.role.code] ?? "neutral"}>{u.role.name}</Badge>
                </TD>
                <TD>
                  <StatusBadge user={u} />
                </TD>
                <TD>
                  <Tooltip content={formatDateTime(u.last_login_at)}>
                    <span className="text-slate-600">{formatRelative(u.last_login_at)}</span>
                  </Tooltip>
                </TD>
                <TD className="text-right">
                  <div className="flex justify-end gap-1">
                    <Tooltip content="Edit">
                      <Button
                        variant="ghost"
                        size="icon"
                        icon={Pencil}
                        aria-label={`Edit ${u.full_name}`}
                        onClick={() => setDialog({ kind: "edit", user: u })}
                      />
                    </Tooltip>
                    <Tooltip content="Reset password">
                      <Button
                        variant="ghost"
                        size="icon"
                        icon={KeyRound}
                        aria-label={`Reset password for ${u.full_name}`}
                        onClick={() => setDialog({ kind: "reset", user: u })}
                      />
                    </Tooltip>
                  </div>
                </TD>
              </motion.tr>
            ))}
          </motion.tbody>
        )}
      </Table>
      {!isLoading && filtered.length === 0 && (
        <EmptyState icon={Search} title="No staff match your search">
          Try a name, username or role.
        </EmptyState>
      )}

      <UserDialog
        open={dialog.kind === "create" || dialog.kind === "edit"}
        user={dialog.kind === "edit" ? dialog.user : null}
        isSelf={dialog.kind === "edit" && dialog.user.id === me.id}
        onClose={closeDialog}
      />
      <ResetPasswordDialog
        user={dialog.kind === "reset" ? dialog.user : null}
        onClose={closeDialog}
      />
    </>
  );
}

function StatusBadge({ user }: { user: UserOut }) {
  const locked = user.locked_until && new Date(user.locked_until) > new Date();
  if (!user.is_active) {
    return (
      <Badge tone="neutral" icon={CircleMinus}>
        Inactive
      </Badge>
    );
  }
  if (locked) {
    return (
      <Tooltip content={`Locked until ${formatDateTime(user.locked_until)}`}>
        <span>
          <Badge tone="danger" icon={Lock}>
            Locked
          </Badge>
        </span>
      </Tooltip>
    );
  }
  return (
    <Badge tone="success" icon={CircleCheck}>
      Active
    </Badge>
  );
}
