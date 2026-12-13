terraform {
    required_version = ">= 1.10"

    required_providers {
        aws    = { source = "hashicorp/aws", version = "~> 6.0" }
        random = { source = "hashicorp/random", version = "~> 3.6" }
    }

    backend "s3" {
        bucket = "doomspedia-tfstate-77e585aa"
        key = "doomspedia/terraform.tfstate"
        region = "eu-west-1"
        encrypt = true
        use_lockfile = true
    }
}

provider "aws" {
    region = "eu-west-1"
    default_tags {
        tags = { Project = "doomspedia" }
    }
}