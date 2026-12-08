# The original imports were unused and have been removed to satisfy linting.


class SimpleVM:
    """Helper object exposing a compact API for the smoke‑API2 tests.

    It bundles the provider instance, its configuration, the SSH key paths and the VM name.
    All Phase‑A … Phase‑E operations are provided as thin wrapper methods.
    """

    def __init__(self, provider, cfg, pub_key, priv_key, vm_name):
        self.provider = provider
        self.cfg = cfg
        self.pub_key = pub_key
        self.priv_key = priv_key
        self.vm_name = vm_name

    # ---------------------------------------------------------------------
    # Phase‑A helpers
    # ---------------------------------------------------------------------
    def check_requirements(self):
        if hasattr(self.provider, "check_requirements"):
            return self.provider.check_requirements()
        return True

    def get_images(self):
        return self.provider.get_images()

    def get_flavors(self):
        return self.provider.get_flavors()

    def get_security_groups(self):
        return self.provider.get_security_groups()

    def get_provider_info(self):
        """Retrieve provider metadata.

        The smoke‑API2 tests expect the ``SimpleVM`` helper to expose a
        ``get_provider_info`` method that proxies to the underlying provider's
        ``get_provider_info`` implementation. All built‑in providers (Multipass,
        Chameleon, AWS, Azure, etc.) implement this method and return a dictionary
        with at least a ``"provider"`` key. This wrapper enables the test suite to
        work uniformly regardless of the specific provider in use.
        """
        return self.provider.get_provider_info()

    def ensure_running(self):
        """Ensure the VM is in the provider's *running* state without creating a duplicate.

        The original implementation unconditionally called ``provider.start`` which
        creates a new VM on providers such as OpenStack.  When ``ensure_running``
        was invoked on a VM that already existed (e.g., the ``simple_vm`` fixture
        created it), the provider would launch a second instance with the same name,
        leading to duplicate VMs.

        Revised logic:
        1️⃣  Check ``provider.exists`` – if the VM exists, verify its status.
        2️⃣  If it is already running (matches ``cfg.running_status``), return ``True``.
        3️⃣  If the VM exists but is not running, attempt to ``start`` it (most providers
            treat ``start`` on an existing stopped VM as a no‑op).
        4️⃣  If the VM does not exist, start it.
        5️⃣  Finally, wait for the expected running state using a generous timeout.
        """
        # 1️⃣  Does the VM already exist?
        if self.provider.exists(self.vm_name):
            # 2️⃣  Verify its current status.
            if self.provider.wait_for_status(
                self.vm_name,
                self.cfg.running_status,
                timeout=60,
            ):
                return True
            # 3️⃣  VM exists but not yet running – try to start it.
            try:
                self.provider.start(name=self.vm_name)
            except Exception as e:
                # ``start`` may raise if the provider does not support starting an
                # existing VM (e.g., OpenStack will raise a conflict).  Swallow the
                # exception because the subsequent wait will handle any remaining
                # state transition.
                self.provider.print(f"⚠️ start on existing VM raised: {e}")
        else:
            # 4️⃣  VM does not exist – create it.
            self.provider.start(name=self.vm_name)

        # 5️⃣  Wait for the VM to become running (use a longer timeout to be safe).
        return self.provider.wait_for_status(
            self.vm_name,
            self.cfg.running_status,
            timeout=600,
        )

    # ---------------------------------------------------------------------
    # Phase‑C – SSH‑key management
    # ---------------------------------------------------------------------
    def upload_key(self, name="smoke-key"):
        return self.provider.upload_key(self.pub_key, name, self.vm_name)

    def verify_key(self, name="smoke-key"):
        from ..lifecycle_unified import verify_key_presence

        return verify_key_presence(
            self.provider,
            self.vm_name,
            self.pub_key,
            self.priv_key,
            self.cfg.connectivity_strategy,
            key_name=name,
        )

    def delete_key(self, name="smoke-key"):
        return self.provider.delete_key(name, self.vm_name)

    # ---------------------------------------------------------------------
    # Phase‑D – shelve / unshelve (if supported)
    # ---------------------------------------------------------------------
    def shelve(self):
        return self.provider.shelve(self.vm_name)

    def unshelve(self):
        return self.provider.unshelve(self.vm_name)

    # ---------------------------------------------------------------------
    # Phase‑E – stop and delete the VM
    # ---------------------------------------------------------------------
    def stop(self):
        return self.provider.stop(self.vm_name)

    def delete(self):
        return self.provider.delete(self.vm_name)
