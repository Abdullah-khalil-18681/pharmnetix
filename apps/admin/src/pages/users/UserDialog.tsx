import { zodResolver } from "@hookform/resolvers/zod";
import { ApiError, unwrap } from "@pharmnetix/api-client";
import { Button, Dialog, Field, Input, PasswordInput, Select, Switch, toast } from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";
import { api, type UserOut } from "@/lib/api";

const rolesQuery = { queryKey: ["roles"], queryFn: () => unwrap(api.GET("/api/v1/roles")) };

const schema = z.object({
  username: z
    .string()
    .trim()
    .toLowerCase()
    .regex(/^[a-z0-9._-]{3,50}$/, "3–50 characters: letters, digits, dot, dash or underscore."),
  full_name: z.string().trim().min(1, "Enter the person's name.").max(120),
  role: z.string().min(1, "Choose a role."),
  password: z.string(),
  is_active: z.boolean(),
});
type Values = z.infer<typeof schema>;

type Props = {
  open: boolean;
  user: UserOut | null;
  isSelf: boolean;
  onClose: () => void;
};

export function UserDialog({ open, user, isSelf, onClose }: Props) {
  const qc = useQueryClient();
  const editing = user !== null;
  const { data: roles } = useQuery({ ...rolesQuery, enabled: open });

  const form = useForm<Values>({ resolver: zodResolver(schema) });
  const { errors } = form.formState;

  useEffect(() => {
    if (!open) return;
    form.reset({
      username: user?.username ?? "",
      full_name: user?.full_name ?? "",
      role: user?.role.code ?? "",
      password: "",
      is_active: user?.is_active ?? true,
    });
  }, [open, user, form]);

  const mutation = useMutation({
    mutationFn: async (v: Values) => {
      if (user) {
        return unwrap(
          api.PATCH("/api/v1/users/{user_id}", {
            params: { path: { user_id: user.id } },
            body: { full_name: v.full_name, role: v.role, is_active: v.is_active },
          }),
        );
      }
      return unwrap(
        api.POST("/api/v1/users", {
          body: {
            username: v.username,
            full_name: v.full_name,
            role: v.role,
            password: v.password,
          },
        }),
      );
    },
    onSuccess: (saved) => {
      qc.invalidateQueries({ queryKey: ["users"] });
      toast.success(editing ? "Changes saved" : "User created", {
        description: editing
          ? saved.full_name
          : `${saved.full_name} can now sign in as @${saved.username}.`,
      });
      onClose();
    },
    onError: (error) => {
      if (!(error instanceof ApiError)) return toast.error("Could not save. Please try again.");
      if (error.status === 409) return form.setError("username", { message: error.message });
      for (const field of ["username", "full_name", "role", "password"] as const) {
        const message = error.fieldError(field);
        if (message) form.setError(field, { message });
      }
      if (!error.details.length) toast.error(error.message);
    },
  });

  const onSubmit = form.handleSubmit((v) => {
    if (!editing && v.password.length < 8) {
      form.setError("password", { message: "Use at least 8 characters." });
      return;
    }
    mutation.mutate(v);
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title={editing ? "Edit user" : "New staff user"}
      description={
        editing
          ? `@${user.username} · usernames cannot be changed.`
          : "They sign in with this username and the password you set."
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" form="user-form" loading={mutation.isPending}>
            {editing ? "Save changes" : "Create user"}
          </Button>
        </>
      }
    >
      <form id="user-form" className="space-y-4" noValidate onSubmit={onSubmit}>
        <Field label="Full name" htmlFor="u-name" error={errors.full_name?.message}>
          <Input
            id="u-name"
            autoComplete="off"
            aria-invalid={!!errors.full_name}
            {...form.register("full_name")}
          />
        </Field>
        {!editing && (
          <Field label="Username" htmlFor="u-username" error={errors.username?.message}>
            <Input
              id="u-username"
              autoComplete="off"
              spellCheck={false}
              aria-invalid={!!errors.username}
              {...form.register("username")}
            />
          </Field>
        )}
        <Field
          label="Role"
          htmlFor="u-role"
          error={errors.role?.message}
          hint={isSelf ? "You cannot change your own role." : undefined}
        >
          <Select
            id="u-role"
            disabled={isSelf}
            aria-invalid={!!errors.role}
            {...form.register("role")}
          >
            <option value="" disabled>
              Choose a role
            </option>
            {roles?.map((r) => (
              <option key={r.code} value={r.code}>
                {r.name}
              </option>
            ))}
          </Select>
        </Field>
        {!editing && (
          <Field
            label="Temporary password"
            htmlFor="u-password"
            error={errors.password?.message}
            hint="At least 8 characters. Ask them to change it after first sign-in."
          >
            <PasswordInput
              id="u-password"
              autoComplete="new-password"
              aria-invalid={!!errors.password}
              {...form.register("password")}
            />
          </Field>
        )}
        {editing && (
          <div className="glass-inset flex items-center justify-between rounded-xl px-4 py-3">
            <div>
              <label htmlFor="u-active" className="text-sm font-medium text-slate-800">
                Account active
              </label>
              <p className="text-[12.5px] text-slate-500">
                {isSelf ? "You cannot deactivate yourself." : "Inactive users cannot sign in."}
              </p>
            </div>
            <Controller
              control={form.control}
              name="is_active"
              render={({ field }) => (
                <Switch
                  id="u-active"
                  checked={field.value}
                  onCheckedChange={field.onChange}
                  disabled={isSelf}
                />
              )}
            />
          </div>
        )}
      </form>
    </Dialog>
  );
}
