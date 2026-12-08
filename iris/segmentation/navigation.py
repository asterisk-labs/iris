"""Which image a user goes to next. Shared by the redirect and JSON routes."""
import flask

from iris.models import Action, User
from iris.ordering import annotation_counts, least_annotated_next, next_in_order
from iris.project import current_project


def user_image_order():
    """The logged-in user and the project's image ids in their order."""
    user = User.query.get(flask.session['user_id'])
    return user, current_project().image_order(user.image_seed)


def next_image_id(user, order, image_id):
    """The image to show after image_id.

    With prioritise_unmarked_images this is the next image in the user's
    order with the fewest annotations, so it depends on what has been saved
    so far and is worked out when the user navigates.
    """
    project = current_project()
    # In a time series "next" is the next location, given by its first date
    first = project.siblings if project.timeseries else (lambda i: [i])
    if project.timeseries:
        order = [i for i in order if first(i)[0] == i]
        image_id = first(image_id)[0]
    if not project['segmentation']['prioritise_unmarked_images']:
        return next_in_order(order, image_id)
    annotations = [(first(a.image_id)[0], a.user_id) for a in Action.query.all()]
    return least_annotated_next(
        order, image_id, annotation_counts(annotations, user.id)
    )
