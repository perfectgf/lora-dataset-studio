"""Rent the machine the person chose, or the next one like it when someone else took it first.

vast.ai's list is a few seconds old when the person confirms, and most refusals only say that the
offer is gone. The confirmation says what LDS then does: with that agreement (``others``), it goes
down the list by itself, for the same GPU and at no more than the price it showed. Any other
refusal, and a rental vast.ai did not confirm, stop here: LDS never asks for a second machine
while it does not know what became of the first request.
"""
from . import machine, vast

TRIES = 5


def _same(offer, chosen):
    return str(offer['id']) == str(chosen.get('id')) or (
        chosen.get('machine_id') is not None and str(offer.get('machine_id')) == str(chosen['machine_id']))


def rent(key, data_dir, chosen, *, others=False, gigabytes=vast.PLAN_GB, disk_gb=vast.DISK_GB):
    """(the rental's record, whether it is another machine than the chosen one)."""
    refused = []
    offer = vast.find_offer(key, chosen, disk_gb=disk_gb)
    while True:
        if offer is None and others and len(refused) < TRIES:
            offer = vast.next_offer(key, chosen, refused, gigabytes=gigabytes, disk_gb=disk_gb)
        if offer is None:
            raise vast.VastError(
                f'This machine was just taken, and LDS found no other {chosen.get("gpu") or "machine"} at this price. '
                'Look again and choose one.' if others else
                'This machine was just taken. Look again and choose another one.', 409)
        try:
            record = machine.rent(key, data_dir, offer)
        except vast.OfferGone:
            refused.append(offer)
            offer = None
            continue
        return record, not _same(offer, chosen)
