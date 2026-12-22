"""Wallet registry service with Postgres-backed persistence (issue #49).

Delegates durable storage to WalletRepository and wraps reads with an optional
Redis-backed read-through cache (WalletCache).  The in-memory dicts have been
removed so that wallet state survives restarts and works across multi-worker
deployments.

Issue #699 — Distributed tracing:
    All public service methods are instrumented with the @traced decorator so
    every wallet operation emits an OpenTelemetry span with relevant attributes.
    This enables end-to-end visibility through dashboards (Jaeger, Grafana Tempo,
    AWS X-Ray) without any additional changes at the call sites.

Issue #701 — Pagination:
    list_wallets() delegates to WalletRepository.list_wallets() and converts
    ORM rows to Pydantic models so the endpoint layer stays thin.
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.endpoints.pagination import pagination_metadata
from app.core.exceptions import ApexConflictError, ApexWalletAlreadyExistsError
from app.core.tracing import traced
from app.models.orm.wallet import WalletORM
from app.models.wallet import (
    AssetBalance,
    Wallet,
    WalletBalanceResponse,
    WalletCreateRequest,
    WalletCreateResponse,
    WalletFundingStateResponse,
    WalletLinkRequest,
    WalletListResponse,
    WalletStatusResponse,
    WalletTrustlineResponse,
)
from app.repositories.wallet_repository import WalletRepository
from app.services.wallet_cache import WalletCache


def _orm_to_pydantic(w: WalletORM) -> Wallet:
    """Convert ORM row to the Pydantic Wallet model."""
    return Wallet(
        user_id=w.user_id,
        public_key=w.public_key,
        created_at=w.created_at,
        last_updated=w.last_updated,
        funded=w.funded,
        active=w.active,
        trustline_ready=w.trustline_ready,
        cached_at=w.cached_at,
        cache_status="fresh",
    )


class WalletRegistry:
    """Wallet lifecycle service backed by Postgres + optional Redis cache.

    Public methods accept a ``db: Session`` parameter so callers (e.g. FastAPI
    route handlers) can inject the request-scoped session.  The ``cache``
    parameter is optional; when provided it acts as a read-through cache.

    Issue #699: every public method is decorated with @traced so all wallet
    operations are visible as named spans in the distributed trace.
    """

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @staticmethod
    def _build_public_key() -> str:
        return f"G{uuid4().hex.upper()}"

    @staticmethod
    def _already_registered(existing: WalletORM) -> ApexWalletAlreadyExistsError:
        """Build the 409 raised when the user already has a wallet (issue #531)."""
        return ApexWalletAlreadyExistsError(
            detail=(
                f"Wallet {existing.id} already registered for user '{existing.user_id}' "
                f"at address '{existing.public_key}'."
            ),
            wallet_id=existing.id,
            user_id=existing.user_id,
            public_key=existing.public_key,
        )

    # ------------------------------------------------------------------
    # Create
    # ------------------------------------------------------------------

    @classmethod
    @traced("wallet.create", attributes={"component": "wallet-registry"})
    def create_wallet(
        cls,
        db: Session,
        payload: WalletCreateRequest,
        cache: WalletCache | None = None,
    ) -> WalletCreateResponse:
        repo = WalletRepository(db)

        existing = repo.get_by_user_id(payload.user_id)
        if existing:
            # Address registration is retried by clients, so a second create is
            # a conflict to report, not a second wallet to create (issue #531).
            raise cls._already_registered(existing)

        public_key = cls._build_public_key()
        try:
            orm = repo.create(user_id=payload.user_id, public_key=public_key)
        except IntegrityError as exc:
            # The pre-check above cannot see a row committed by a concurrent
            # request, so the unique constraint is the real arbiter. Roll the
            # failed transaction back to leave the session usable, re-read the
            # row the winner inserted, and report the same 409.
            db.rollback()
            winner = repo.get_by_user_id(payload.user_id)
            if winner is None:
                raise
            raise cls._already_registered(winner) from exc

        wallet = _orm_to_pydantic(orm)
        if cache:
            cache.set(f"addr:{public_key}", wallet.model_dump(mode="json"))

        return WalletCreateResponse(
            **wallet.model_dump(),
            message="Wallet created. Please fund with at least 1 XLM to activate.",
        )

    # ------------------------------------------------------------------
    # Link
    # ------------------------------------------------------------------

    @classmethod
    @traced("wallet.link", attributes={"component": "wallet-registry"})
    def link_wallet(
        cls,
        db: Session,
        payload: WalletLinkRequest,
        cache: WalletCache | None = None,
    ) -> Wallet:
        """Link a wallet to a user with comprehensive conflict detection (BE-032).

        Conflict detection rules:
        1. User already linked to a different address → 409
        2. Address already linked to a different user → 409
        3. Same user + same address → Idempotent update (allowed)
        4. No conflicts → Create new link

        Uses a single batch query to fetch both user_id and public_key
        lookups in one round-trip (#771).
        """
        repo = WalletRepository(db)

        existing_by_user, existing_by_address = repo.get_by_user_id_or_public_key(payload.user_id, payload.public_key)

        # Check 1: User already linked to different address
        if existing_by_user and existing_by_user.public_key != payload.public_key:
            raise ApexConflictError(
                detail=f"User '{payload.user_id}' is already linked to wallet '{existing_by_user.public_key}'. "
                f"Cannot link to '{payload.public_key}'.",
                fields={"user_id": "already linked to a different wallet"},
            )

        # Check 2: Address already linked to different user
        if existing_by_address and existing_by_address.user_id != payload.user_id:
            raise ApexConflictError(
                detail=f"Wallet address '{payload.public_key}' is already linked to user "
                f"'{existing_by_address.user_id}'. Cannot link to '{payload.user_id}'.",
                fields={"public_key": "already linked to a different user"},
            )

        # Check 3: Idempotent - same user + same address
        if existing_by_user and existing_by_user.public_key == payload.public_key:
            orm = repo.update(
                existing_by_user,
                funded=payload.funded,
                trustline_ready=payload.trustline_ready,
            )
            wallet = _orm_to_pydantic(orm)
            if cache:
                cache.set(f"addr:{wallet.public_key}", wallet.model_dump(mode="json"))
            return wallet

        # Check 4: No conflicts - create new link
        orm = repo.create(
            user_id=payload.user_id,
            public_key=payload.public_key,
            funded=payload.funded,
            trustline_ready=payload.trustline_ready,
        )
        wallet = _orm_to_pydantic(orm)
        if cache:
            cache.set(f"addr:{wallet.public_key}", wallet.model_dump(mode="json"))
        return wallet

    # ------------------------------------------------------------------
    # Read helpers
    # ------------------------------------------------------------------

    @classmethod
    def _fetch_wallet(
        cls,
        db: Session,
        user_id: str,
        cache: WalletCache | None = None,
    ) -> Wallet | None:
        """Internal helper: fetch from cache or DB, update cache on miss."""
        cache_key = f"user:{user_id}"
        if cache:
            cached = cache.get(cache_key)
            if cached:
                return Wallet(**cached)

        repo = WalletRepository(db)
        orm = repo.get_by_user_id(user_id)
        if orm is None:
            return None

        wallet = _orm_to_pydantic(orm)
        repo.touch_cache(orm)
        if cache:
            cache.set(cache_key, wallet.model_dump(mode="json"))
        return wallet

    @classmethod
    def _fetch_by_address(
        cls,
        db: Session,
        address: str,
        cache: WalletCache | None = None,
    ) -> Wallet | None:
        """Internal helper: fetch by public key from cache or DB."""
        cache_key = f"addr:{address}"
        if cache:
            cached = cache.get(cache_key)
            if cached:
                return Wallet(**cached)

        repo = WalletRepository(db)
        orm = repo.get_by_public_key(address)
        if orm is None:
            return None

        wallet = _orm_to_pydantic(orm)
        if cache:
            cache.set(cache_key, wallet.model_dump(mode="json"))
        return wallet

    # ------------------------------------------------------------------
    # Public read methods
    # ------------------------------------------------------------------

    @classmethod
    @traced("wallet.get", attributes={"component": "wallet-registry"})
    def get_wallet(
        cls,
        db: Session,
        user_id: str,
        cache: WalletCache | None = None,
    ) -> Wallet | None:
        return cls._fetch_wallet(db, user_id, cache=cache)

    @classmethod
    @traced("wallet.get_balance", attributes={"component": "wallet-registry"})
    def get_balance(
        cls,
        db: Session,
        address: str,
        cache: WalletCache | None = None,
    ) -> WalletBalanceResponse | None:
        wallet = cls._fetch_by_address(db, address, cache=cache)
        if not wallet:
            return None

        xlm_balance = "1.0000000" if wallet.funded else "0.0000000"
        balances: dict[str, AssetBalance] = {
            "XLM": AssetBalance(balance=xlm_balance, asset_type="native"),
        }
        if wallet.trustline_ready:
            balances["USDC"] = AssetBalance(
                balance="0.0000000",
                asset_type="credit_alphanum4",
                asset_code="USDC",
                asset_issuer="TEST_ISSUER",
            )
        return WalletBalanceResponse(
            address=address,
            balances=balances,
            last_updated=wallet.last_updated,
            cache_status=wallet.cache_status,
            cache_ttl_seconds=None,
            cached_at=wallet.cached_at,
        )

    @classmethod
    @traced("wallet.get_status", attributes={"component": "wallet-registry"})
    def get_status(
        cls,
        db: Session,
        user_id: str,
        cache: WalletCache | None = None,
    ) -> WalletStatusResponse | None:
        wallet = cls.get_wallet(db, user_id, cache=cache)
        if not wallet:
            return None
        return WalletStatusResponse(
            user_id=wallet.user_id,
            public_key=wallet.public_key,
            funded=wallet.funded,
            trustline_ready=wallet.trustline_ready,
            usable=wallet.funded and wallet.trustline_ready and wallet.active,
            active=wallet.active,
            last_updated=wallet.last_updated,
            cache_status=wallet.cache_status,
            cache_ttl_seconds=None,
            cached_at=wallet.cached_at,
        )

    @classmethod
    @traced("wallet.get_trustline", attributes={"component": "wallet-registry"})
    def get_trustline(
        cls,
        db: Session,
        user_id: str,
        cache: WalletCache | None = None,
    ) -> WalletTrustlineResponse | None:
        wallet = cls.get_wallet(db, user_id, cache=cache)
        if not wallet:
            return None
        error = None if wallet.trustline_ready else "Trustline not established. Fund wallet and set up USDC trustline."
        return WalletTrustlineResponse(
            user_id=wallet.user_id,
            public_key=wallet.public_key,
            trustline_ready=wallet.trustline_ready,
            trustline_error=error,
            cache_status=wallet.cache_status,
            cached_at=wallet.cached_at,
        )

    @classmethod
    @traced("wallet.get_funding_state", attributes={"component": "wallet-registry"})
    def get_funding_state(
        cls,
        db: Session,
        user_id: str,
        cache: WalletCache | None = None,
    ) -> WalletFundingStateResponse | None:
        wallet = cls.get_wallet(db, user_id, cache=cache)
        if not wallet:
            return None
        error = None if wallet.funded else "Wallet is not funded. Send at least 1 XLM to activate."
        return WalletFundingStateResponse(
            user_id=wallet.user_id,
            public_key=wallet.public_key,
            funded=wallet.funded,
            funding_error=error,
            cache_status=wallet.cache_status,
            cached_at=wallet.cached_at,
        )

    # ------------------------------------------------------------------
    # List (pagination, issue #701)
    # ------------------------------------------------------------------

    @classmethod
    @traced("wallet.list", attributes={"component": "wallet-registry"})
    def list_wallets(
        cls,
        db: Session,
        page: int = 1,
        page_size: int = 20,
        include_total: bool = True,
    ) -> WalletListResponse:
        """Return a paginated list of wallets (issue #701).

        Delegates to WalletRepository.list_wallets() which uses a
        COUNT(*) OVER() window function to retrieve total count and
        items in one query pass.
        """
        repo = WalletRepository(db)
        result = repo.list_wallets(page=page, page_size=page_size, include_total=include_total)
        metadata = pagination_metadata(
            result["total"], page_size, (page - 1) * page_size, len(result["items"])
        )
        return WalletListResponse(
            items=[_orm_to_pydantic(orm) for orm in result["items"]],
            total=result["total"],
            page=result["page"],
            page_size=result["page_size"],
            limit=metadata["limit"],
            offset=metadata["offset"],
            next=metadata["next"],
            has_more=metadata["has_more"],
        )
